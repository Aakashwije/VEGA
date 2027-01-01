"""Calendar, weather and the morning briefing.

Calendar reads Apple Calendar through EventKit from JavaScript for
Automation, so recurring events expand properly and no extra Python packages
are needed. macOS asks for calendar access once, in the name of whichever app
started Core (VEGA.app, or your terminal).

Weather comes from Open-Meteo: free, no key.
"""

import datetime as dt
import json
import subprocess
from pathlib import Path

import httpx

from .memory import Memory

# argv: start ISO, end ISO, "1" to ask for access if not yet decided.
CALENDAR_JXA = r"""
ObjC.import('EventKit');
function run(argv) {
  const store = $.EKEventStore.alloc.init;
  let status = Number($.EKEventStore.authorizationStatusForEntityType($.EKEntityTypeEvent));
  // 0 not determined · 1 restricted · 2 denied · 3 full access · 4 write only
  if (status === 0 && argv[2] === '1') {
    let done = false;
    const cb = (granted, err) => { done = true; };
    if (store.respondsToSelector('requestFullAccessToEventsWithCompletion:')) {
      store.requestFullAccessToEventsWithCompletion(cb);
    } else {
      store.requestAccessToEntityTypeCompletion($.EKEntityTypeEvent, cb);
    }
    const until = $.NSDate.dateWithTimeIntervalSinceNow(30);
    while (!done && $.NSDate.date.compare(until) < 0) {
      $.NSRunLoop.currentRunLoop.runUntilDate($.NSDate.dateWithTimeIntervalSinceNow(0.2));
    }
    status = Number($.EKEventStore.authorizationStatusForEntityType($.EKEntityTypeEvent));
  }
  if (status !== 3) return JSON.stringify({error: status === 0 ? 'not_determined' : 'denied'});
  const iso = $.NSISO8601DateFormatter.alloc.init;
  const pred = store.predicateForEventsWithStartDateEndDateCalendars(
    iso.dateFromString(argv[0]), iso.dateFromString(argv[1]), $());
  const events = ObjC.unwrap(store.eventsMatchingPredicate(pred)) || [];
  const out = events.map(e => ({
    title: ObjC.unwrap(e.title) || '(untitled)',
    start: ObjC.unwrap(iso.stringFromDate(e.startDate)),
    end: ObjC.unwrap(iso.stringFromDate(e.endDate)),
    all_day: !!e.allDay,
    calendar: ObjC.unwrap(e.calendar.title),
    location: ObjC.unwrap(e.location) || '',
  }));
  out.sort((a, b) => a.start < b.start ? -1 : 1);
  return JSON.stringify({events: out});
}
"""


class CalendarUnavailable(Exception):
    pass


def calendar_events(day: dt.date, request_access: bool = True) -> list[dict]:
    """Events on `day` across all calendars, sorted by start, times in local time."""
    tz = dt.datetime.now().astimezone().tzinfo
    start = dt.datetime.combine(day, dt.time.min, tzinfo=tz)
    end = start + dt.timedelta(days=1)
    try:
        r = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", CALENDAR_JXA,
             start.isoformat(), end.isoformat(), "1" if request_access else "0"],
            capture_output=True, text=True, timeout=45,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        raise CalendarUnavailable("Calendar didn't answer") from e
    try:
        data = json.loads(r.stdout.strip() or "{}")
    except json.JSONDecodeError as e:
        raise CalendarUnavailable(r.stderr.strip()[:200] or "unreadable reply from Calendar") from e
    if data.get("error") == "not_determined":
        raise CalendarUnavailable("calendar access hasn't been set up yet. Ask me what's on your calendar to allow it")
    if data.get("error"):
        raise CalendarUnavailable(
            "calendar access is off. Allow VEGA under System Settings › Privacy & Security › Calendars")
    events = []
    for e in data.get("events", []):
        e["start"] = dt.datetime.fromisoformat(e["start"]).astimezone(tz)
        e["end"] = dt.datetime.fromisoformat(e["end"]).astimezone(tz)
        events.append(e)
    return events


def parse_day(text: str, today: dt.date | None = None) -> dt.date:
    today = today or dt.date.today()
    t = (text or "today").strip().lower()
    if t in {"", "today"}:
        return today
    if t == "tomorrow":
        return today + dt.timedelta(days=1)
    if t == "yesterday":
        return today - dt.timedelta(days=1)
    weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    if t in weekdays:
        return today + dt.timedelta(days=(weekdays.index(t) - today.weekday()) % 7 or 7)
    return dt.date.fromisoformat(t)


def format_events(events: list[dict], day: dt.date, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    when = {today: "today", today + dt.timedelta(days=1): "tomorrow"}.get(day, day.strftime("%A %d %B"))
    if not events:
        return f"Nothing on the calendar {when}."
    lines = [f"{len(events)} event{'s' if len(events) != 1 else ''} {when}:"]
    for e in events:
        time = "all day" if e["all_day"] else f"{e['start']:%H:%M}–{e['end']:%H:%M}"
        where = f" @ {e['location']}" if e.get("location") else ""
        lines.append(f"- {time} {e['title']}{where} ({e['calendar']})")
    return "\n".join(lines)


# ---- weather ---------------------------------------------------------------
WMO = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers",
    95: "thunderstorms", 96: "thunderstorms with hail", 99: "thunderstorms with hail",
}
_geo_cache: dict[str, dict] = {}


class WeatherUnavailable(Exception):
    pass


def geocode(city: str) -> dict:
    key = city.strip().lower()
    if key not in _geo_cache:
        r = httpx.get("https://geocoding-api.open-meteo.com/v1/search",
                      params={"name": city.strip(), "count": 1}, timeout=8)
        r.raise_for_status()
        results = r.json().get("results") or []
        if not results:
            raise WeatherUnavailable(f"I couldn't find a place called {city}")
        g = results[0]
        _geo_cache[key] = {"name": g["name"], "country": g.get("country", ""),
                           "lat": g["latitude"], "lon": g["longitude"]}
    return _geo_cache[key]


def weather(city: str) -> dict:
    if not city.strip():
        raise WeatherUnavailable("no city given. Set VEGA_CITY in .env")
    try:
        place = geocode(city)
        r = httpx.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["lat"], "longitude": place["lon"], "timezone": "auto", "forecast_days": 1,
            "current": "temperature_2m,apparent_temperature,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        }, timeout=8)
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise WeatherUnavailable(f"the weather service didn't answer ({type(e).__name__})") from e
    d = r.json()
    cur, day = d["current"], d["daily"]
    return {
        "place": place["name"],
        "temp": round(cur["temperature_2m"]),
        "feels_like": round(cur["apparent_temperature"]),
        "conditions": WMO.get(cur["weather_code"], "unsettled"),
        "high": round(day["temperature_2m_max"][0]),
        "low": round(day["temperature_2m_min"][0]),
        "rain_chance": day["precipitation_probability_max"][0] or 0,
    }


def format_weather(w: dict) -> str:
    feels = f", feels like {w['feels_like']}°" if abs(w["feels_like"] - w["temp"]) >= 3 else ""
    rain = f", {w['rain_chance']}% chance of rain" if w["rain_chance"] >= 20 else ""
    return (f"{w['place']}: {w['temp']}° and {w['conditions']}{feels}. "
            f"High {w['high']}°, low {w['low']}°{rain}.")


# ---- briefing ---------------------------------------------------------------
def _a(n: int) -> str:
    """'a' or 'an' before a spoken number: an 8, an 11, an 18, an 80…"""
    return "an" if str(n).startswith("8") or n in (11, 18) else "a"


def compose(user: str, city: str, memory: Memory, now: dt.datetime | None = None,
            request_calendar: bool = False, calendar: bool = True) -> dict:
    """The briefing as structured sections plus a short spoken paragraph.

    It never asks for calendar access by default: an unanswered macOS prompt
    would hold up the whole briefing. `calendar=False` (no calendar on this
    computer) leaves the calendar out altogether.
    """
    now = now or dt.datetime.now()
    part = "morning" if now.hour < 12 else "afternoon" if now.hour < 18 else "evening"
    out: dict = {"greeting": f"Good {part}, {user}.", "date": f"{now:%A %d %B}, {now:%H:%M}"}
    spoken = [out["greeting"], f"It's {now:%A %d %B}."]

    try:
        w = weather(city)
        out["weather"] = w
        rain = f" with {_a(w['rain_chance'])} {w['rain_chance']}% chance of rain" if w["rain_chance"] >= 30 else ""
        spoken.append(f"In {w['place']} it's {w['temp']} degrees and {w['conditions']}, "
                      f"heading for {w['high']}{rain}.")
    except (WeatherUnavailable, httpx.HTTPError, KeyError) as e:
        out["weather_error"] = str(e)

    try:
        if not calendar:
            raise CalendarUnavailable("there's no calendar on this computer")
        events = calendar_events(now.date(), request_access=request_calendar)
        upcoming = [e for e in events if e["all_day"] or e["end"].replace(tzinfo=None) > now]
        out["events"] = [{**e, "start": e["start"].isoformat(), "end": e["end"].isoformat()} for e in events]
        if not upcoming:
            spoken.append("Your calendar is clear for the rest of the day.")
        else:
            first = upcoming[0]
            at = "all day" if first["all_day"] else f"at {first['start']:%H:%M}"
            more = f", and {len(upcoming) - 1} more after that" if len(upcoming) > 1 else ""
            spoken.append(f"You have {len(upcoming)} event{'s' if len(upcoming) != 1 else ''} "
                          f"left today, starting with {first['title']} {at}{more}.")
    except CalendarUnavailable as e:
        if calendar:
            out["calendar_error"] = str(e)

    notes = memory.notes()
    out["notes"] = notes[:5]
    if notes:
        spoken.append(f"You have {len(notes)} open to-do{'s' if len(notes) != 1 else ''}, "
                      f"the first being {notes[0]['text']}.")
    out["text"] = " ".join(spoken)
    return out


class BriefingSchedule:
    """Remembers whether today's briefing has been given (survives restarts)."""

    def __init__(self, path: Path, until_hour: int = 12):
        self.path = path
        self.until_hour = until_hour

    def due(self, now: dt.datetime | None = None) -> bool:
        now = now or dt.datetime.now()
        if now.hour >= self.until_hour:
            return False
        try:
            last = self.path.read_text().strip()
        except OSError:
            last = ""
        return last != now.date().isoformat()

    def mark_done(self, now: dt.datetime | None = None) -> None:
        now = now or dt.datetime.now()
        self.path.write_text(now.date().isoformat())
