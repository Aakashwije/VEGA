"""VEGA's toolbox: things the local brain can do on this Mac."""

import inspect
import json
import re
import subprocess
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

import psutil

from . import mac
from .memory import Memory

# confirm(tool_name, human_readable_action) -> approved?
Confirm = Callable[[str, str], bool]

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
                    "required": [
                        k for k, prm in inspect.signature(self.fn).parameters.items()
                        if k in self.params and prm.default is inspect.Parameter.empty
                    ],
                },
            },
        }


# Single commands that only read state run without asking. Anything with
# pipes, redirects, chaining or substitution still needs the user's OK.
READ_ONLY = {"date", "cal", "uptime", "whoami", "hostname", "sw_vers", "pwd", "ls", "df", "du",
             "which", "ps", "top", "vm_stat", "pmset", "system_profiler", "networksetup", "ifconfig"}


def is_read_only(command: str) -> bool:
    if re.search(r"[|;&><`$\n]", command) or re.search(r"\s-(delete|exec|w)\b", command):
        return False
    words = command.split()
    return bool(words) and words[0] in READ_ONLY and not (words[0] == "top" and "-l" not in words)


def weather(place: str) -> str:
    """Current conditions and today's range from wttr.in (free, no API key)."""
    import certifi, ssl

    url = f"https://wttr.in/{urllib.parse.quote(place)}?format=j1"
    ctx = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "curl"}),
                                timeout=10, context=ctx) as r:
        d = json.load(r)
    now, today = d["current_condition"][0], d["weather"][0]
    rain = max(int(h.get("chanceofrain", 0)) for h in today.get("hourly", [{}]))
    return (f"{place}: {now['weatherDesc'][0]['value']}, {now['temp_C']}°C (feels like {now['FeelsLikeC']}°C), "
            f"humidity {now['humidity']}%. Today {today['mintempC']}–{today['maxtempC']}°C, "
            f"chance of rain up to {rain}%.")


def _run(cmd: list[str], timeout: int = 15) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


class Toolbox:
    def __init__(self, memory: Memory, confirm: Confirm, cloud_available: bool):
        self.memory = memory
        self.confirm = confirm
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
        if name == "run_shell" and re.fullmatch(r"\s*echo\b[^|;&><`$]*", str(args.get("command", ""))):
            return "Not run: echo only prints text. Answer the user directly instead."
        if tool.needs_confirm and not (name == "run_shell" and is_read_only(args.get("command", ""))):
            detail = ", ".join(f"{k}={v!r}" for k, v in args.items())
            if not self.confirm(name, detail):
                return "The user declined this action. Do not retry it."
        try:
            return str(tool.fn(**args))
        except subprocess.TimeoutExpired:
            return "Error: the command timed out."
        except (mac.AppleScriptError, ValueError, OSError) as e:
            return f"Error: {e}"
        except Exception as e:  # surfaced to the model so it can recover
            return f"Error: {type(e).__name__}: {e}"

    def _register_all(self, cloud_available: bool) -> None:
        mem = self.memory

        @self.add("get_weather", "Current weather and today's forecast for a place.",
                  {"place": ("string", "City or place, e.g. 'Colombo'. Use where the user lives if not said.")})
        def get_weather(place):
            return weather(place)

        @self.add("system_status", "Get this Mac's CPU, memory, disk and battery status.")
        def system_status():
            vm = psutil.virtual_memory()
            disk = psutil.disk_usage("/")
            batt = psutil.sensors_battery()
            parts = [
                f"CPU {psutil.cpu_percent(interval=0.3):.0f}%",
                f"Memory {vm.used / 2**30:.1f}/{vm.total / 2**30:.0f} GB",
                f"Disk {disk.free / 2**30:.0f} GB free of {disk.total / 2**30:.0f} GB",
            ]
            if batt:
                parts.append(f"Battery {batt.percent:.0f}% ({'charging' if batt.power_plugged else 'on battery'})")
            return "; ".join(parts)

        @self.add("open_app", "Open a macOS application by name.",
                  {"name": ("string", "App name, e.g. 'Safari', 'Spotify', 'Visual Studio Code'")})
        def open_app(name):
            r = _run(["open", "-a", name])
            return f"Opened {name}." if r.returncode == 0 else f"Could not open {name}: {r.stderr.strip()}"

        @self.add("open_url", "Open a website in the default browser.",
                  {"url": ("string", "Full URL, e.g. https://github.com")})
        def open_url(url):
            if not url.startswith(("http://", "https://")):
                url = "https://" + url
            _run(["open", url])
            return f"Opened {url}."

        @self.add("set_volume", "Set the Mac's output volume.",
                  {"level": ("integer", "Volume from 0 (mute) to 100")})
        def set_volume(level):
            level = max(0, min(100, int(level)))
            _run(["osascript", "-e", f"set volume output volume {level}"])
            return f"Volume set to {level}%."

        @self.add("run_shell", "Run a zsh shell command on this Mac and return its output. Only "
                  "when the user asks for a command or no other tool fits; never for chit-chat.",
                  {"command": ("string", "The shell command to run")}, needs_confirm=True)
        def run_shell(command):
            r = subprocess.run(command, shell=True, capture_output=True, text=True,
                               timeout=60, executable="/bin/zsh")
            out = (r.stdout + r.stderr).strip() or "(no output)"
            return f"exit {r.returncode}\n{out[:4000]}"

        @self.add("remember", "Save a lasting fact about the user: preferences (including how they "
                  "want to be addressed), where they live, people, plans.",
                  {"fact": ("string", "The fact in third person, e.g. 'Lives in Sri Lanka', "
                                      "'Wants to be called sir'")})
        def remember(fact):
            mem.add_fact(fact)
            return "Saved to long-term memory."

        @self.add("create_calendar_event", "Add an event to the Mac Calendar app (syncs to Google "
                  "Calendar if that account is in Calendar). Use for meetings, deadlines and plans.",
                  {"title": ("string", "Event title"),
                   "start": ("string", "Local start time as YYYY-MM-DD HH:MM, worked out from Now"),
                   "duration_minutes": ("integer", "Length in minutes, 60 if not said"),
                   "alert_minutes": ("integer", "Alert this many minutes before; 15 if not said")})
        def create_calendar_event(title, start, duration_minutes=60, alert_minutes=15):
            return mac.create_event(title, start, int(duration_minutes or 60),
                                    alert_minutes=int(15 if alert_minutes is None else alert_minutes))

        @self.add("list_calendar_events", "List events from the Mac Calendar app.",
                  {"days_from_today": ("integer", "0 = today, 1 = tomorrow"),
                   "days": ("integer", "How many days to include, usually 1")})
        def list_calendar_events(days_from_today=0, days=1):
            return mac.list_events(int(days_from_today or 0), int(days or 1))

        @self.add("create_reminder", "Add a to-do to the Reminders app, optionally with a due time.",
                  {"title": ("string", "What to be reminded about"),
                   "due": ("string", "Local due time as YYYY-MM-DD HH:MM, or empty for none")})
        def create_reminder(title, due=""):
            return mac.create_reminder(title, due or "")

        @self.add("create_apple_note", "Write a note in the Apple Notes app.",
                  {"title": ("string", "Note title"), "body": ("string", "Note text")})
        def create_apple_note(title, body=""):
            return mac.create_note(title, body or "")

        if cloud_available:
            @self.add(ESCALATE, "Hand this request to a much stronger cloud model. Use it for deep "
                      "reasoning, long-form writing, coding, system design, maths, research or "
                      "anything you are not confident you can answer well.",
                      {"task": ("string", "The task restated clearly with all needed context")})
            def escalate(task):  # handled by the brain, never actually called
                return task
