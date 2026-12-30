"""VEGA's toolbox: things the local brain can do on the computer it runs on."""

import datetime
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import psutil

from . import briefing, documents, system, vision, web
from .memory import Memory

# confirm(tool_name, human_readable_action) -> approved?
Confirm = Callable[[str, str], bool]
# see(question, jpeg_bytes) -> what a vision model says about the image
See = Callable[[str, bytes], str]

ESCALATE = "escalate_to_expert"


@dataclass
class Tool:
    name: str
    description: str
    params: dict[str, tuple[str, str]]  # name -> (json type, description)
    fn: Callable[..., str]
    needs_confirm: bool = False

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": {
                        k: {"type": t, "description": d} for k, (t, d) in self.params.items()
                    },
                    "required": list(self.params),
                },
            },
        }


class Toolbox:
    def __init__(self, memory: Memory, confirm: Confirm, cloud_available: bool,
                 search_backends: tuple[str, ...] = (), city: str = "", user_name: str = "sir",
                 see: See | None = None, docs: "documents.DocumentStore | None" = None,
                 host: "system.Host | None" = None):
        self.memory = memory
        self.host = host or system.host
        self.confirm = confirm
        self.search_backends = search_backends
        self.city = city
        self.user_name = user_name
        self.see = see
        self.docs = docs
        self.tools: dict[str, Tool] = {}
        self._register_all(cloud_available)

    def add(self, name, description, params=None, needs_confirm=False):
        def deco(fn):
            self.tools[name] = Tool(name, description, params or {}, fn, needs_confirm)
            return fn
        return deco

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    def call(self, name: str, args: dict[str, Any]) -> str:
        tool = self.tools.get(name)
        if tool is None:
            return f"Error: unknown tool '{name}'."
        if tool.needs_confirm:
            detail = ", ".join(f"{k}={v!r}" for k, v in args.items())
            if not self.confirm(name, detail):
                return "The user declined this action. Do not retry it."
        try:
            return str(tool.fn(**args))
        except subprocess.TimeoutExpired:
            return "Error: the command timed out."
        except Exception as e:  # surfaced to the model so it can recover
            return f"Error: {type(e).__name__}: {e}"

    def _register_all(self, cloud_available: bool) -> None:
        mem = self.memory

        @self.add("get_datetime", "Get the current local date, time and weekday.")
        def get_datetime():
            return datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")

        host = self.host
        on = f"this {host.device}"  # "this Mac", "this computer", "this Jetson"

        readings = "CPU, memory, disk and battery" if host.kind == "mac" else "CPU, GPU, memory, disk, temperature"
        @self.add("system_status", f"Get {on}'s {readings} status.")
        def system_status():
            vm = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            extra = host.stats()
            parts = [
                f"CPU {psutil.cpu_percent(interval=0.3):.0f}%",
                f"Memory {vm.used / 2**30:.1f}/{vm.total / 2**30:.0f} GB",
                f"Disk {disk.free / 2**30:.0f} GB free of {disk.total / 2**30:.0f} GB",
            ]
            if extra.get("gpu") is not None:
                parts.append(f"GPU {extra['gpu']:.0f}%")
            temps = extra.get("temps") or {}
            if temps:
                parts.append("Temperature " + ", ".join(f"{k.upper()} {v:.0f}°C" for k, v in temps.items()))
            if batt := extra.get("battery"):
                parts.append(f"Battery {batt['percent']:.0f}% ({'charging' if batt['plugged'] else 'on battery'})")
            if mode := extra.get("power_mode"):
                parts.append(f"Power mode {mode}")
            return "; ".join(parts)

        if host.has(system.APPS):
            @self.add("open_app", f"Open an application on {on} by name.",
                      {"name": ("string", "App name, e.g. 'Firefox', 'Spotify', 'Visual Studio Code'")})
            def open_app(name):
                return host.open_app(name)

            @self.add("open_url", "Open a website in the default browser.",
                      {"url": ("string", "Full URL, e.g. https://github.com")})
            def open_url(url):
                if not url.startswith(("http://", "https://")):
                    url = "https://" + url
                return host.open_url(url)

        if host.has(system.AUDIO):
            @self.add("set_volume", f"Set {on}'s output volume.",
                      {"level": ("integer", "Volume from 0 (mute) to 100")})
            def set_volume(level):
                return host.set_volume(level)

            @self.add("set_mute", f"Mute or unmute {on}'s audio while keeping the previous volume level.",
                      {"muted": ("boolean", "true to mute, false to unmute")})
            def set_mute(muted):
                return host.set_mute(bool(muted))

            @self.add("adjust_volume", f"Raise or lower {on}'s volume by a relative percentage.",
                      {"delta": ("integer", "Positive to turn up (e.g. 15) or negative to turn down (e.g. -15)")})
            def adjust_volume(delta):
                return host.adjust_volume(int(delta))

        if host.has(system.MEDIA):
            player = host.player_name
            @self.add("spotify_control", f"Control music playback in {player} (play, pause, toggle, next, "
                      "previous, status).",
                      {"action": ("string", "One of: play, pause, toggle, next, previous, status")})
            def spotify_control(action):
                return host.media_control(action)

            @self.add("spotify_play", "Play a song, artist, album, playlist, or Spotify URL/URI on Spotify.",
                      {"query": ("string", "Song/artist search query or Spotify URL/URI")})
            def spotify_play(query):
                return host.media_play(query)

        alert = "a notification and sound" if host.has(system.NOTIFY) else "an alert"
        @self.add("set_timer", f"Set a countdown timer that alerts with {alert}.",
                  {"minutes": ("number", "Duration in minutes (e.g. 5 or 0.5 for 30 seconds)"),
                   "label": ("string", "Short label for the timer, e.g. 'Coffee' or 'Stand up'")})
        def set_timer(minutes, label="Timer"):
            secs = max(1, int(round(float(minutes) * 60)))
            info = system.timers.add(secs, label)
            return f"Timer #{info['id']} set for {minutes:g} min ({info['label']})."

        @self.add("list_timers", "List active countdown timers and their remaining time.")
        def list_timers():
            active = system.timers.list_active()
            if not active:
                return "No active timers."
            return "\n".join(f"#{t['id']} {t['label']}: {t['remaining_seconds']}s left" for t in active)

        if host.has(system.REMINDERS):
            @self.add("add_reminder", f"Create a native Apple Reminder on {on}.",
                      {"title": ("string", "Reminder title"),
                       "due_minutes": ("integer", "Optional minutes from now (0 for no due time)")})
            def add_reminder(title, due_minutes=0):
                due = int(due_minutes) if due_minutes and int(due_minutes) > 0 else None
                return host.add_reminder(title, due_minutes=due)
        else:
            @self.add("add_reminder", "Remind the user of something: saves it as a to-do and, with a due "
                      f"time, alerts with {alert} when it's due.",
                      {"title": ("string", "What to remind them of"),
                       "due_minutes": ("integer", "Optional minutes from now (0 for no due time)")})
            def add_reminder(title, due_minutes=0):
                title = title.strip()
                if not title:
                    return "Reminder title cannot be empty."
                note = mem.add_note(title)
                due = int(due_minutes) if due_minutes and int(due_minutes) > 0 else 0
                if not due:
                    return f"Added reminder “{title}” to your to-dos (#{note})."
                system.timers.add(due * 60, "Reminder", message=title)
                return f"I'll remind you about “{title}” in {due} min (also saved as to-do #{note})."

        if host.has(system.APPS):
            @self.add("quit_app", f"Quit a running application on {on} gracefully.",
                      {"name": ("string", "Application name, e.g. 'Spotify', 'Slack', 'Firefox'")})
            def quit_app(name):
                return host.quit_app(name)

        if host.has(system.DARK_MODE):
            @self.add("set_dark_mode", "Switch the desktop appearance between Dark Mode and Light Mode.",
                      {"enabled": ("boolean", "true for Dark Mode, false for Light Mode")})
            def set_dark_mode(enabled):
                return host.set_dark_mode(bool(enabled))

        if host.has(system.CLIPBOARD):
            @self.add("get_clipboard", "Read the current text contents of the clipboard.")
            def get_clipboard():
                return host.get_clipboard()

            @self.add("set_clipboard", "Copy text onto the clipboard.",
                      {"text": ("string", "Text to copy to clipboard")})
            def set_clipboard(text):
                return host.set_clipboard(text)

        if host.has(system.SCREENSHOT):
            @self.add("take_screenshot", f"Capture a screenshot of {on} and save it to the Desktop.")
            def take_screenshot():
                return host.take_screenshot()

        if self.see and host.has(system.SCREEN_VISION):
            @self.add("look_at_screen", "Look at the user's screen right now and answer a question about "
                      "it: what's open, an error message, text to read or summarise.",
                      {"question": ("string", "What to find out, e.g. 'What does this error say?'")})
            def look_at_screen(question):
                try:
                    image = vision.capture_screen()
                except vision.ScreenUnavailable as e:
                    return f"I can't see the screen: {e}."
                return "What the screen shows: " + self.see(question, image)

        if host.has(system.LOCK):
            @self.add("lock_screen", f"Lock {on}'s screen / sleep the display immediately.")
            def lock_screen():
                return host.lock_screen()

        shell_name = Path(host.shell).name
        @self.add("run_shell", f"Run a {shell_name} shell command on {on} and return its output. "
                  "Use only when no other tool fits.",
                  {"command": ("string", "The shell command to run")}, needs_confirm=True)
        def run_shell(command):
            r = subprocess.run(command, shell=True, capture_output=True, text=True,  # nosec B602
                               timeout=60, executable=host.shell)
            out = (r.stdout + r.stderr).strip() or "(no output)"
            return f"exit {r.returncode}\n{out[:4000]}"

        @self.add("remember", "Save a lasting fact about the user (preferences, people, plans).",
                  {"fact": ("string", "The fact, written in third person, e.g. 'Prefers dark mode'")})
        def remember(fact):
            mem.add_fact(fact)
            return "Saved to long-term memory."

        @self.add("add_note", "Add a note or to-do item.", {"text": ("string", "The note text")})
        def add_note(text):
            return f"Added note #{mem.add_note(text)}."

        @self.add("list_notes", "List the user's open notes and to-dos.")
        def list_notes():
            notes = mem.notes()
            return "\n".join(f"#{n['id']}: {n['text']}" for n in notes) or "No open notes."

        @self.add("complete_note", "Mark a note or to-do as done.",
                  {"id": ("integer", "The note number")})
        def complete_note(id):
            return "Marked done." if mem.complete_note(int(id)) else f"No note #{id}."

        if host.has(system.CALENDAR):
            @self.add("calendar", "List the user's Apple Calendar events for a day.",
                      {"day": ("string", "today, tomorrow, a weekday name, or YYYY-MM-DD")})
            def calendar(day="today"):
                try:
                    d = briefing.parse_day(day)
                except ValueError:
                    return f"Error: '{day}' isn't a day I understand. Use today, tomorrow, a weekday or YYYY-MM-DD."
                try:
                    return briefing.format_events(briefing.calendar_events(d), d)
                except briefing.CalendarUnavailable as e:
                    return f"I can't read the calendar: {e}."

        home = f" (the user's home city is {self.city})" if self.city else ""
        @self.add("weather", f"Get the current weather and today's forecast for a city{home}.",
                  {"city": ("string", "City name" + (f", e.g. '{self.city}'" if self.city else ""))})
        def weather(city=""):
            try:
                return briefing.format_weather(briefing.weather(city or self.city))
            except briefing.WeatherUnavailable as e:
                return f"Weather is unavailable: {e}."

        cal = "today's calendar and " if host.has(system.CALENDAR) else ""
        @self.add("daily_briefing", f"Give the user's briefing: date, weather, {cal}to-dos. "
                  "Use for 'good morning', 'brief me' or 'what's my day like'.")
        def daily_briefing():
            return briefing.compose(self.user_name, self.city, mem, calendar=host.has(system.CALENDAR))["text"]

        if self.docs and self.docs.embedder:
            @self.add("search_documents", "Search the user's own documents (PDFs, notes, files they added "
                      "to VEGA) by meaning. Use it for questions about their files, contracts, manuals or notes.",
                      {"query": ("string", "What to look for, e.g. 'notice period in my contract'")})
            def search_documents(query):
                return documents.format_hits(query, self.docs.search(query))

            @self.add("add_document", f"Add a PDF or text file, or a whole folder, from {on} to the "
                      "user's searchable documents.",
                      {"path": ("string", "File or folder path, e.g. '~/Downloads/lease.pdf'")}, needs_confirm=True)
            def add_document(path):
                target = Path(path).expanduser()
                try:
                    if target.is_dir():
                        done = self.docs.add_folder(target)
                        ok = [d for d in done if d.get("status") == "ready"]
                        return f"Added {len(ok)} of {len(done)} files from {target.name} to your documents."
                    doc = self.docs.add_file(target)
                    return f"Added {doc['name']} ({doc['chunks']} passages). You can ask me about it now."
                except ValueError as e:
                    return f"Couldn't add it: {e}."

        if self.search_backends:
            @self.add("web_search", "Search the web. Use it for news, current events, prices, scores, "
                      "facts you aren't sure of, or anything after your training data.",
                      {"query": ("string", "A short search query, e.g. 'Sri Lanka vs India score'")})
            def web_search(query):
                try:
                    return web.format_results(query, web.search(query, self.search_backends))
                except web.SearchUnavailable as e:
                    return f"Web search is unavailable right now ({e}). Tell the user."

            @self.add("read_webpage", "Read the main text of a web page, e.g. a web_search result.",
                      {"url": ("string", "The full http(s) URL")})
            def read_webpage(url):
                try:
                    return web.read_page(url)
                except ValueError as e:
                    return f"Error: can't read that page: {e}."

        if cloud_available:
            @self.add(ESCALATE, "Hand this request to a much stronger cloud model. Use it for deep "
                      "reasoning, long-form writing, coding, system design, maths, research or "
                      "anything you are not confident you can answer well.",
                      {"task": ("string", "The task restated clearly with all needed context")})
            def escalate(task):  # handled by the brain, never actually called
                return task
