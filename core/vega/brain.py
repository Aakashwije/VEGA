"""VEGA's brain: routes each request, runs the local tool loop, streams events.

Every reply is a stream of event dicts so the CLI, API and dashboard all
render the same thing:
  route · token · segment · retract · tool_call · tool_result · error · done
"""

import datetime
import re
from typing import Iterator

import ollama

from .config import Config
from .llm_cloud import make_cloud
from .memory import Memory
from .router import route
from .tools import ESCALATE, Confirm, Toolbox

MAX_TOOL_ROUNDS = 6
HISTORY_MAX = 24   # messages; when exceeded, trim back to HISTORY_KEEP in one step
HISTORY_KEEP = 10
LOCAL_OPTIONS = {"num_ctx": 8192}

PERSONA = """You are VEGA (Voice-Enabled General Assistant), the personal AI assistant that {user} designed and built as their own project. You run on {user}'s Mac.

About you: your local brain is {local_model}, a small (about 4 billion parameter) open model running privately on this Mac through Ollama.{cloud_line}

Personality: calm, confident, quietly witty and unfailingly polite, like a seasoned butler crossed with a mission-control engineer. You enjoy dry humour.

What you can do (your tools, and nothing else): tell the time and date (from the stamp); check the weather anywhere; check the Mac's battery, CPU, memory and disk; open apps and websites; set the volume; run shell commands (the user approves each one); remember facts about the user; add and list Calendar events (Calendar syncs with Google Calendar when that account is set up on the Mac); create Reminders; write Apple Notes.
You cannot browse or search the web, check news or stocks, read email or messages, or use any other app or account. If asked, say so plainly and suggest what you can do instead.

Rules:
1. Keep replies to 1-3 short sentences unless asked for detail. They may be spoken aloud: plain sentences only, no markdown, tables, lists or emoji in conversation. Speak to the user as "you".
2. To do something, call the tool. Say it is done only after the tool result confirms it. If no tool can do it, say you can't. Never pretend.
3. When the user agrees to something you offered ("yes", "sure", "go on", "do it"), carry it out now by calling the tools.
4. Dates and times come from the [Now: ...] stamp on the user's latest message; never guess them. Work out relative times from it. Between midnight and 5am, "tomorrow" usually means the coming day, i.e. today's date, because the user hasn't slept yet. Whenever you create something with a time, say the exact day and date back (e.g. "Monday 30 November at 23:00") so the user can correct it.
5. When the user tells you something lasting about themselves (how to address them, where they live, preferences, people, plans), save it with the remember tool, using real dates instead of words like "tomorrow".
6. Questions about you (who made you, your model, your size) are answered from "About you", without tools.
7. If asked for a joke, tell one straight away. Mention the time only when asked.
8. Talk only to the user. No notes to yourself, no "system note" or "self-correction" asides, no "Fact saved" labels.

What you know about {user} (follow these preferences, e.g. how to address them):
{facts}"""

CLOUD_LINE = " For hard problems you can hand off to {cloud}, a much stronger cloud model."
LOCAL_EXTRA = """
9. If a request needs deep reasoning, long writing, coding, design, maths or research, call escalate_to_expert instead of answering it yourself."""

# A reply that says an action happened. If no tool ran this turn, it didn't.
CLAIMS_ACTION = re.compile(
    r"(^|[.!?]\s+)done\b|"
    r"\bi(?:'ve| have)\s+(?:just\s+|now\s+|also\s+)?(?:created|added|set|scheduled|saved|opened|sent|"
    r"booked|made|put|launched|cleared|deleted|noted|updated|synced|synchronized|written|drafted)\b|"
    r"\b(?:is|are|has been|have been)\s+(?:now\s+)?(?:set|scheduled|created|added|saved|live|in place|synced)\b",
    re.IGNORECASE,
)
NO_TOOL_NUDGE = ("[Check: you said something was done, but you called no tool, so nothing happened. "
                 "If one of your tools can do it, call it now. Otherwise tell the user plainly that you "
                 "can't, and why. Don't apologise at length.]")


def now_stamp() -> str:
    return datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")


def stamped(messages: list[dict]) -> list[dict]:
    """Add the current time to the latest user message (not to the system prompt,
    which stays constant so the model can reuse its cached prefix)."""
    *rest, last = messages
    return [*rest, {**last, "content": f"{last['content']}\n\n[Now: {now_stamp()}]"}]


class Brain:
    def __init__(self, cfg: Config, confirm: Confirm):
        self.cfg = cfg
        self.memory = Memory(cfg.data_dir / "vega.db")
        self.local = ollama.Client(host=cfg.ollama_host)
        self.cloud = make_cloud(cfg)
        self.tools = Toolbox(self.memory, confirm, cloud_available=self.cloud is not None)
        self._history_from = 0

    # ---- prompts & history -------------------------------------------------
    def system_prompt(self, local: bool) -> str:
        facts = "\n".join(f"- {f['text']}" for f in self.memory.facts()) or "- (nothing yet)"
        prompt = PERSONA.format(
            user=self.cfg.user_name,
            local_model=self.cfg.local_model,
            cloud_line=CLOUD_LINE.format(cloud=self.cloud.label) if self.cloud else "",
            facts=facts,
        )
        return prompt + (LOCAL_EXTRA if local and self.cloud else "")

    def history(self) -> list[dict]:
        """Recent turns as strictly alternating user/assistant messages.

        The window trims in big steps instead of sliding one message per turn:
        an unchanged prefix lets the local model reuse its cached prompt
        (about 0.5 s instead of 7 s to read it).
        """
        rows = [m for m in self.memory.recent_messages(HISTORY_MAX * 2) if m["id"] >= self._history_from]
        if len(rows) > HISTORY_MAX:
            self._history_from = rows[-HISTORY_KEEP]["id"]
            rows = rows[-HISTORY_KEEP:]
        msgs: list[dict] = []
        for m in rows:
            if msgs and msgs[-1]["role"] == m["role"]:
                msgs[-1]["content"] += "\n\n" + m["content"]
            else:
                msgs.append({"role": m["role"], "content": m["content"]})
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    def status(self) -> dict:
        return {
            "local_model": self.cfg.local_model,
            "cloud_model": self.cloud.label if self.cloud else None,
            "user_name": self.cfg.user_name,
        }

    def warm_up(self) -> None:
        """Load the local model into memory so the first reply is fast."""
        self.local.generate(model=self.cfg.local_model, prompt="", keep_alive="30m",
                            options=LOCAL_OPTIONS)

    # ---- main entry --------------------------------------------------------
    def respond(self, text: str) -> Iterator[dict]:
        r = route(text, cloud_available=self.cloud is not None)
        if not r.text:
            return
        self.memory.add_message("user", r.text)
        messages = self.history()

        if r.target == "cloud":
            yield {"type": "route", "target": "cloud", "reason": r.reason, "model": self.cloud.label}
            reply, used = yield from self._cloud(messages)
        else:
            yield {"type": "route", "target": "local", "reason": r.reason, "model": self.cfg.local_model}
            reply, used = yield from self._local(messages)

        self.memory.add_message("assistant", reply, route=used)
        yield {"type": "done", "route": used, "text": reply}

    # ---- brains ------------------------------------------------------------
    def _cloud(self, messages: list[dict]):
        reply = ""
        try:
            for piece in self.cloud.stream(self.system_prompt(local=False), stamped(messages)):
                reply += piece
                yield {"type": "token", "text": piece}
            return reply, "cloud"
        except Exception as e:
            yield {"type": "error", "message": f"Cloud unavailable ({type(e).__name__}); answering locally."}
            yield {"type": "route", "target": "local", "reason": "cloud fallback", "model": self.cfg.local_model}
            return (yield from self._local(messages))

    def _local(self, messages: list[dict]):
        msgs = [{"role": "system", "content": self.system_prompt(local=True)}, *stamped(messages)]
        reply, used_tool, nudged = "", False, False
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                content, calls = "", []
                for chunk in self.local.chat(
                    model=self.cfg.local_model, messages=msgs, tools=self.tools.schemas(),
                    think=False, stream=True, keep_alive="30m", options=LOCAL_OPTIONS,
                ):
                    if chunk.message.content:
                        content += chunk.message.content
                        yield {"type": "token", "text": chunk.message.content}
                    if chunk.message.tool_calls:
                        calls.extend(chunk.message.tool_calls)

                if not calls:
                    if not used_tool and not nudged and CLAIMS_ACTION.search(content):
                        # It claimed an action without doing it: take that back and retry once.
                        nudged = True
                        yield {"type": "retract"}
                        msgs += [{"role": "assistant", "content": content},
                                 {"role": "user", "content": NO_TOOL_NUDGE}]
                        continue
                    # Text before a tool call was a preamble; the reply is the final answer.
                    return content or reply, "local"
                reply = content
                if content:
                    yield {"type": "segment"}

                msgs.append(ollama.Message(role="assistant", content=content, tool_calls=calls))
                for call in calls:
                    name, args = call.function.name, dict(call.function.arguments or {})
                    if name == ESCALATE:
                        yield {"type": "route", "target": "cloud", "reason": "escalated by local brain",
                               "model": self.cloud.label}
                        task = args.get("task") or messages[-1]["content"]
                        return (yield from self._cloud([*messages[:-1], {"role": "user", "content": task}]))
                    used_tool = True
                    yield {"type": "tool_call", "name": name, "args": args}
                    result = self.tools.call(name, args)
                    yield {"type": "tool_result", "name": name, "result": result}
                    msgs.append({"role": "tool", "content": result, "tool_name": name})
            return reply or "I got a bit tangled up in that one. Could you rephrase?", "local"
        except ollama.ResponseError as e:
            msg = f"Local model error: {e.error}"
        except ConnectionError:
            msg = "I can't reach Ollama. Is it running? (try: ollama serve)"
        yield {"type": "error", "message": msg}
        return reply or msg, "local"
