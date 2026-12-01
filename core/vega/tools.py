"""VEGA's toolbox: things the local brain can do on this Mac."""

import datetime
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any, Callable

import psutil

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
                    "required": list(self.params),
                },
            },
        }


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

        @self.add("run_shell", "Run a zsh shell command on this Mac and return its output. "
                  "Use only when no other tool fits.",
                  {"command": ("string", "The shell command to run")}, needs_confirm=True)
        def run_shell(command):
            shell_bin = shutil.which("zsh") or "/bin/sh"
            r = subprocess.run(command, shell=True, capture_output=True, text=True,  # nosec B602
                               timeout=60, executable=shell_bin)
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

        if cloud_available:
            @self.add(ESCALATE, "Hand this request to a much stronger cloud model. Use it for deep "
                      "reasoning, long-form writing, coding, system design, maths, research or "
                      "anything you are not confident you can answer well.",
                      {"task": ("string", "The task restated clearly with all needed context")})
            def escalate(task):  # handled by the brain, never actually called
                return task
