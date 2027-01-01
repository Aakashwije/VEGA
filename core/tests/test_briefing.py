"""Unit tests for calendar, weather and the morning briefing (macOS and network faked)."""

import datetime as dt
import json
import subprocess
import types

import httpx
import pytest
from vega import briefing
from vega.router import needs_tools
from vega.tools import Toolbox

TZ = dt.datetime.now().astimezone().tzinfo
SAT = dt.date(2026, 12, 26)


def _at(hour, minute=0, day=SAT):
    return dt.datetime.combine(day, dt.time(hour, minute), tzinfo=TZ)


def _event(title, start, end, all_day=False):
    return {"title": title, "start": start, "end": end, "all_day": all_day, "calendar": "Work", "location": ""}


def test_parse_day():
    assert briefing.parse_day("today", SAT) == SAT
    assert briefing.parse_day("Tomorrow", SAT) == dt.date(2026, 12, 27)
    assert briefing.parse_day("monday", SAT) == dt.date(2026, 12, 28)
    assert briefing.parse_day("saturday", SAT) == dt.date(2027, 1, 2), "a weekday means the next one"
    assert briefing.parse_day("2027-01-05", SAT) == dt.date(2027, 1, 5)
    with pytest.raises(ValueError):
        briefing.parse_day("someday", SAT)


def test_calendar_events_parses_jxa_output(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        out = {"events": [{"title": "Standup", "start": "2026-12-26T04:30:00Z", "end": "2026-12-26T04:45:00Z",
                           "all_day": False, "calendar": "Work", "location": "Zoom"}]}
        return types.SimpleNamespace(stdout=json.dumps(out), stderr="")

    monkeypatch.setattr(briefing.subprocess, "run", fake_run)
    [e] = briefing.calendar_events(SAT, request_access=False)
    assert seen["cmd"][:3] == ["osascript", "-l", "JavaScript"] and seen["cmd"][-1] == "0"
    assert e["start"] == dt.datetime(2026, 12, 26, 4, 30, tzinfo=dt.UTC)
    assert e["start"].tzinfo is not None


@pytest.mark.parametrize("reply,match", [
    (types.SimpleNamespace(stdout='{"error": "denied"}', stderr=""), "Privacy & Security"),
    (types.SimpleNamespace(stdout='{"error": "not_determined"}', stderr=""), "Ask me what's on your calendar"),
    (types.SimpleNamespace(stdout="", stderr="execution error: boom"), "boom"),
])
def test_calendar_events_reports_denied_and_script_errors(monkeypatch, reply, match):
    if reply.stdout == "":
        reply.stdout = "not json"
    monkeypatch.setattr(briefing.subprocess, "run", lambda *a, **k: reply)
    with pytest.raises(briefing.CalendarUnavailable, match=match):
        briefing.calendar_events(SAT)


def test_calendar_timeout(monkeypatch):
    def slow(*a, **k):
        raise subprocess.TimeoutExpired("osascript", 75)
    monkeypatch.setattr(briefing.subprocess, "run", slow)
    with pytest.raises(briefing.CalendarUnavailable):
        briefing.calendar_events(SAT)


def test_format_events():
    assert briefing.format_events([], SAT, today=SAT) == "Nothing on the calendar today."
    text = briefing.format_events([
        _event("Holiday", _at(0), _at(0) + dt.timedelta(days=1), all_day=True),
        {**_event("Lunch with Kavi", _at(13), _at(14)), "location": "Barefoot"},
    ], dt.date(2026, 12, 27), today=SAT)
    assert text.splitlines() == [
        "2 events tomorrow:",
        "- all day Holiday (Work)",
        "- 13:00–14:00 Lunch with Kavi @ Barefoot (Work)",
    ]


FORECAST = {
    "current": {"temperature_2m": 26.6, "apparent_temperature": 30.2, "weather_code": 2},
    "daily": {"temperature_2m_max": [30.4], "temperature_2m_min": [24.1],
              "precipitation_probability_max": [40], "weather_code": [80]},
}


@pytest.fixture
def fake_open_meteo(monkeypatch):
    calls = []

    def handler(req: httpx.Request):
        calls.append(req.url.host)
        if req.url.host.startswith("geocoding"):
            return httpx.Response(200, json={"results": [
                {"name": "Colombo", "country": "Sri Lanka", "latitude": 6.93, "longitude": 79.85}]})
        return httpx.Response(200, json=FORECAST)

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(briefing.httpx, "get",
                        lambda url, **kw: httpx.Client(transport=transport).get(url, **kw))
    briefing._geo_cache.clear()
    return calls


def test_weather_and_geocode_cache(fake_open_meteo):
    w = briefing.weather("Colombo")
    assert w == {"place": "Colombo", "temp": 27, "feels_like": 30, "conditions": "partly cloudy",
                 "high": 30, "low": 24, "rain_chance": 40}
    assert briefing.format_weather(w) == ("Colombo: 27° and partly cloudy, feels like 30°. "
                                          "High 30°, low 24°, 40% chance of rain.")
    briefing.weather("colombo ")
    assert fake_open_meteo.count("geocoding-api.open-meteo.com") == 1


def test_weather_errors(monkeypatch):
    with pytest.raises(briefing.WeatherUnavailable, match="VEGA_CITY"):
        briefing.weather("")
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"results": []}))
    monkeypatch.setattr(briefing.httpx, "get",
                        lambda url, **kw: httpx.Client(transport=transport).get(url, **kw))
    briefing._geo_cache.clear()
    with pytest.raises(briefing.WeatherUnavailable, match="Atlantis"):
        briefing.weather("Atlantis")


def test_compose_speaks_weather_remaining_events_and_todos(monkeypatch, fake_open_meteo, tmp_memory):
    asked = []

    def events(day, request_access=True):
        asked.append(request_access)
        return [
        _event("Gym", _at(6), _at(7)),
        _event("Standup", _at(10), _at(10, 15)),
        _event("Lunch", _at(13), _at(14)),
        ]

    monkeypatch.setattr(briefing, "calendar_events", events)
    tmp_memory.add_note("Buy milk")
    b = briefing.compose("Aakash", "Colombo", tmp_memory, now=_at(8, 15).replace(tzinfo=None))
    assert b["greeting"] == "Good morning, Aakash."
    assert b["text"] == (
        "Good morning, Aakash. It's Saturday 26 December. "
        "In Colombo it's 27 degrees and partly cloudy, heading for 30 with a 40% chance of rain. "
        "You have 2 events left today, starting with Standup at 10:00, and 1 more after that. "
        "You have 1 open to-do, the first being Buy milk."
    )
    assert len(b["events"]) == 3 and isinstance(b["events"][0]["start"], str)
    assert asked == [False], "the briefing must not trigger the calendar permission prompt"


def test_spoken_articles():
    assert [briefing._a(n) for n in (8, 11, 18, 20, 80, 86, 100)] == ["an", "an", "an", "a", "an", "an", "a"]


def test_compose_survives_missing_calendar_and_weather(monkeypatch, tmp_memory):
    def no_calendar(day, request_access=True):
        raise briefing.CalendarUnavailable("calendar access hasn't been granted")
    monkeypatch.setattr(briefing, "calendar_events", no_calendar)
    b = briefing.compose("Aakash", "", tmp_memory, now=dt.datetime(2026, 12, 26, 19, 0))
    assert b["text"] == "Good evening, Aakash. It's Saturday 26 December."
    assert "VEGA_CITY" in b["weather_error"] and "granted" in b["calendar_error"]


def test_schedule_once_per_morning(tmp_path):
    s = briefing.BriefingSchedule(tmp_path / "briefing.txt", until_hour=12)
    morning = dt.datetime(2026, 12, 26, 8, 0)
    assert s.due(morning)
    s.mark_done(morning)
    assert not s.due(morning.replace(hour=9))
    assert not s.due(dt.datetime(2026, 12, 27, 13, 0)), "not after the cut-off"
    assert s.due(dt.datetime(2026, 12, 27, 7, 0))


def test_briefing_tools(monkeypatch, fake_open_meteo, tmp_memory):
    monkeypatch.setattr(briefing, "calendar_events", lambda day, request_access=True: [])
    tb = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False, city="Colombo", user_name="Aakash")
    assert "Colombo" in tb.tools["weather"].description
    assert tb.call("weather", {"city": ""}).startswith("Colombo: 27°")
    assert tb.call("calendar", {"day": "tomorrow"}) == "Nothing on the calendar tomorrow."
    assert "isn't a day" in tb.call("calendar", {"day": "someday"})
    assert tb.call("daily_briefing", {}).startswith("Good ")


@pytest.mark.parametrize("text", ["will it rain today", "what's on my calendar", "brief me", "am I free at 3"])
def test_router_offers_tools_for_day_questions(text):
    assert needs_tools(text)


def test_briefing_leaves_the_calendar_out_where_there_is_none(monkeypatch, tmp_memory):
    def never(*a, **k):
        raise AssertionError("no calendar to read on this computer")
    monkeypatch.setattr(briefing, "calendar_events", never)
    monkeypatch.setattr(briefing, "weather", lambda city: (_ for _ in ()).throw(briefing.WeatherUnavailable("x")))
    out = briefing.compose("sir", "", tmp_memory, now=dt.datetime(2027, 1, 2, 8, 0), calendar=False)
    assert "calendar_error" not in out and "events" not in out
    assert "calendar" not in out["text"].lower()
