"""macOS app automation via AppleScript: Calendar, Reminders and Notes.

Values are passed as `osascript` arguments (never pasted into the script),
so titles with quotes or other special characters are safe. The first use of
each app triggers a macOS permission prompt for the terminal running VEGA.
If a Google account is added to the Calendar app, events created in its
calendar sync to Google Calendar.
"""

import datetime
import subprocess

MKDATE = """
on mkdate(y, m, d, hh, mm)
    set dt to current date
    set day of dt to 1
    set year of dt to y
    set month of dt to m
    set day of dt to d
    set hours of dt to hh
    set minutes of dt to mm
    set seconds of dt to 0
    return dt
end mkdate
"""

CREATE_EVENT = MKDATE + """
on run argv
    set {theTitle, calName, notesText} to {item 1 of argv, item 2 of argv, item 3 of argv}
    set s to my mkdate((item 4 of argv) as integer, (item 5 of argv) as integer, (item 6 of argv) as integer, (item 7 of argv) as integer, (item 8 of argv) as integer)
    set e to s + ((item 9 of argv) as integer) * minutes
    set alertMins to (item 10 of argv) as integer
    tell application "Calendar"
        if calName is "" then
            set cal to first calendar whose writable is true
        else
            set cal to first calendar whose name is calName
        end if
        tell cal
            set ev to make new event at end with properties {summary:theTitle, start date:s, end date:e, description:notesText}
        end tell
        if alertMins ≥ 0 then
            tell ev to make new display alarm at end with properties {trigger interval:(0 - alertMins)}
        end if
        return name of cal
    end tell
end run
"""

LIST_EVENTS = """
on run argv
    set d1 to current date
    set time of d1 to 0
    set d1 to d1 + ((item 1 of argv) as integer) * days
    set d2 to d1 + ((item 2 of argv) as integer) * days
    set out to ""
    tell application "Calendar"
        repeat with c in calendars
            set evs to (every event of c whose start date ≥ d1 and start date < d2)
            repeat with ev in evs
                set out to out & (summary of ev) & " | " & ((start date of ev) as string) & " | " & (name of c) & linefeed
            end repeat
        end repeat
    end tell
    return out
end run
"""

CREATE_REMINDER = MKDATE + """
on run argv
    set theTitle to item 1 of argv
    tell application "Reminders"
        if (count of argv) > 1 then
            set d to my mkdate((item 2 of argv) as integer, (item 3 of argv) as integer, (item 4 of argv) as integer, (item 5 of argv) as integer, (item 6 of argv) as integer)
            make new reminder with properties {name:theTitle, remind me date:d, due date:d}
        else
            make new reminder with properties {name:theTitle}
        end if
    end tell
end run
"""

CREATE_NOTE = """
on run argv
    tell application "Notes"
        make new note with properties {name:(item 1 of argv), body:(item 2 of argv)}
    end tell
end run
"""


class AppleScriptError(RuntimeError):
    pass


def osascript(script: str, *args: str, timeout: int = 30) -> str:
    r = subprocess.run(["osascript", "-", *args], input=script, capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode != 0:
        msg = r.stderr.strip()
        if "-1743" in msg or "Not authorized" in msg:
            msg = ("macOS blocked access. Allow it in System Settings → Privacy & Security → "
                   "Automation for the terminal running VEGA, then try again.")
        raise AppleScriptError(msg)
    return r.stdout.strip()


def parse_when(when: str) -> datetime.datetime:
    """Accept 'YYYY-MM-DD HH:MM' or ISO 'YYYY-MM-DDTHH:MM'."""
    try:
        return datetime.datetime.fromisoformat(when.strip().replace(" ", "T", 1))
    except ValueError:
        raise ValueError(f"'{when}' is not a date like 2026-12-01 23:00") from None


def _parts(dt: datetime.datetime) -> list[str]:
    return [str(dt.year), str(dt.month), str(dt.day), str(dt.hour), str(dt.minute)]


def friendly(dt: datetime.datetime) -> str:
    return dt.strftime("%A %d %B at %H:%M")


def create_event(title: str, start: str, duration_minutes: int = 60, calendar: str = "",
                 notes: str = "", alert_minutes: int = 15) -> str:
    dt = parse_when(start)
    cal = osascript(CREATE_EVENT, title, calendar, notes, *_parts(dt),
                    str(int(duration_minutes)), str(int(alert_minutes)))
    return f"Created event '{title}' on {friendly(dt)} in calendar '{cal}'."


def list_events(days_from_today: int = 0, days: int = 1) -> str:
    out = osascript(LIST_EVENTS, str(int(days_from_today)), str(max(1, int(days))), timeout=60)
    return out or "No events in that period."


def create_reminder(title: str, due: str = "") -> str:
    if due:
        dt = parse_when(due)
        osascript(CREATE_REMINDER, title, *_parts(dt))
        return f"Created reminder '{title}' for {friendly(dt)}."
    osascript(CREATE_REMINDER, title)
    return f"Created reminder '{title}'."


def create_note(title: str, body: str = "") -> str:
    osascript(CREATE_NOTE, title, body or title)
    return f"Created Apple Note '{title}'."
