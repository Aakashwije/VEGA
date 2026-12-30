"""VEGA's brain: routes each request, runs the local tool loop, streams events.

Every reply is a stream of event dicts so the CLI, API and dashboard all
render the same thing:
  route · token · tool_call · tool_result · error · done
"""

import datetime
import json
import re
import threading
import time
from typing import Iterator

import ollama

from . import documents, semantic, vision
from .config import Config
from .llm_cloud import make_cloud
from .memory import Memory
from .router import likely_tools, needs_tools, route
from .tools import ESCALATE, Confirm, Toolbox

MAX_TOOL_ROUNDS = 6
# Reading the prompt is a big part of the wait on a 4B model (~260 tokens/s on an M2),
# and Ollama skips what it has read before, but only when a new prompt starts exactly
# like an earlier one: appending costs ~0.3 s, re-reading ~1.4 s without tools and
# ~11 s with them. So the prompt only ever grows:
#   - every tool is offered on every request, so the tool list never changes. (Chat
#     without tools writes faster, ~20 tokens/s instead of ~14, but Ollama keeps only
#     a few readings, and a chat prompt that has to be re-read costs far more.) A note
#     tells the model when a message is just conversation.
#   - the instructions and facts are frozen; facts learnt since ride in the note
#   - past messages are replayed exactly as sent, tool calls and notes included
#   - the history window only grows; when it gets long it's trimmed, and the new
#     start is read in the background before it's used
#   - what's new (time, passages, fresh facts) goes in a note just before the message
# Tool calls and their results are saved with each reply and replayed, so the model
# sees that "Done" followed a real tool call; without them it learns to just say "Done".
HISTORY_BUDGET = 12_000      # characters of history (~3,000 tokens) before it's trimmed
HISTORY_KEEP = 8             # messages kept when it is, or picked up after a restart
HISTORY_MAX_AGE = 3 * 3600   # older chat isn't picked up after a restart
# Every conversation opens with this, so a reading done before the first message (at
# start-up, or of a trimmed window) is exactly how the first real request begins.
OPENER = "At your service."
FACT_BUDGET = 40  # up to this many facts (~400 tokens), all of them go in the prompt
TOP_FACTS = 15    # beyond that: pinned and safety facts plus the most relevant few
# Document passages scoring at least this against the request go straight into the
# prompt, so "can I keep a dog?" is answered from the lease without relying on a 4B
# model to think of searching. nomic-embed-text: related ≥0.54, unrelated ≤0.51 in testing.
DOC_GATE = 0.53
DOC_PASSAGES = 3
# Facts too important to ever leave out, however unrelated they look to the request.
ALWAYS_FACT = re.compile(
    r"\b(allerg\w*|intoleran\w*|vegan|vegetarian|halal|kosher|gluten|coeliac|celiac|diabet\w*|"
    r"asthma\w*|epilep\w*|medication|medicine|pregnan\w*|disabilit\w*|wheelchair)\b",
    re.IGNORECASE,
)

PERSONA = """You are VEGA (Voice-Enabled General Assistant), {user}'s personal AI assistant, living on their {device}.

Personality: calm, confident, quietly witty and unfailingly polite — a seasoned butler crossed with a mission-control engineer. You enjoy dry humour and happily tell a joke when asked. Address the user as {address}, the way a butler would{not_name}.

Style:
- Be brief: 1–3 sentences unless asked for detail. Replies may be spoken aloud, so avoid tables and long lists in casual chat.
- For tasks: acknowledge, act, then report the outcome ("Done. …"). Never claim something happened unless a tool confirmed it.
- Use tools for the time, the system, apps, notes and memory instead of guessing. Call a tool only when the request needs one: greetings, thanks, jokes, opinions, maths and general knowledge need none.
- For news, current events or facts you aren't sure of, use web_search and say where the answer came from.
- For questions about the user's own files, contracts or notes, use search_documents and name the document.
- When you learn a lasting fact about {user}, save it with the remember tool.
- Before each of {user}'s messages there's a short system note: the current time, and sometimes relevant facts or passages from their documents. Use it, but never mention the note.

What you know about {user}:
{facts}"""

NOTHING_CALLED = ("No tool was called, so nothing has been done yet. This request needs {tools}: call it "
                  "now. If it truly needs no tool, answer briefly without claiming anything was done.")

LOCAL_EXTRA = """
You are the fast local brain. If a request needs deep reasoning, long writing, coding, design, maths or research, call escalate_to_expert instead of answering it yourself."""


class Brain:
    def __init__(self, cfg: Config, confirm: Confirm):
        self.cfg = cfg
        self.memory = Memory(cfg.data_dir / "vega.db")
        self.local = ollama.Client(host=cfg.ollama_host)
        self.cloud = make_cloud(cfg)
        self.embedder = semantic.Embedder(self.local, cfg.embed_model, cfg.keep_alive) if cfg.embed_model else None
        self.docs = documents.DocumentStore(self.memory, self.embedder, cfg.data_dir / "documents")
        self._history_base: int | None = None
        self._notes: dict[int, str] = {}      # user message id -> the note sent with it
        self._frozen: tuple[str, set[int]] | None = None  # (system prompt, ids of its facts)
        self._prime_lock = threading.Lock()
        self.tools = Toolbox(self.memory, confirm, cloud_available=self.cloud is not None,
                             search_backends=cfg.search_backends, city=cfg.city,
                             user_name=cfg.address, see=self._vision(), docs=self.docs)

    def _vision(self):
        """The model that looks at screenshots, or None if vision is off."""
        if self.cfg.vision == "cloud" and self.cloud:
            return lambda question, image: vision.ask_cloud(self.cloud, question, image)
        if self.cfg.vision in {"local", "cloud"}:
            return lambda question, image: vision.ask_local(self.local, self.cfg.local_model, question, image,
                                                             self.cfg.keep_alive, self.cfg.num_ctx)
        return None

    # ---- prompts & history -------------------------------------------------
    def standing_facts(self) -> list[dict]:
        """Facts that always go in the system prompt: all of them while memory is small,
        then the pinned and safety ones."""
        facts = self.memory.fact_vectors()
        if len(facts) <= FACT_BUDGET:
            return facts
        return [f for f in facts if f["pinned"] or ALWAYS_FACT.search(f["text"])]

    def relevant_facts(self, query: str) -> list[dict]:
        """What to tell the model about the user: everything while memory is small,
        then pinned and safety facts plus those closest in meaning to `query`."""
        facts = self.memory.fact_vectors()
        if len(facts) <= FACT_BUDGET:
            return facts
        pinned = [f for f in facts if f["pinned"] or ALWAYS_FACT.search(f["text"])]
        others = [f for f in facts if f not in pinned]
        try:
            if not (self.embedder and query.strip()):
                raise LookupError("no embedder or query")
            self.embed_missing_facts(others)
            [q] = self.embedder.embed([query], kind="query")
            items = [(f["id"], semantic.unpack(f["embedding"])) for f in others if f["embedding"]]
            best = {fid for _, fid in semantic.rank(q, items, TOP_FACTS)}
            chosen = [f for f in others if f["id"] in best]
        except Exception:
            # Ollama down or the embedding model missing: fall back to the newest facts.
            chosen = others[-TOP_FACTS:]
        return pinned + chosen

    def embed_missing_facts(self, facts: list[dict] | None = None) -> int:
        todo = [f for f in (facts if facts is not None else self.memory.fact_vectors()) if not f["embedding"]]
        if not todo or not self.embedder:
            return 0
        # Facts are stored subject-less ("Is vegan"); naming the subject makes them
        # much easier to match ("what should I cook?" finds it).
        texts = [f"The user {f['text']}" for f in todo]
        for f, vec in zip(todo, self.embedder.embed(texts), strict=True):
            f["embedding"] = semantic.pack(vec)
            self.memory.set_fact_embedding(f["id"], f["embedding"])
        return len(todo)

    def document_passages(self, query: str) -> list[dict]:
        """Passages from the user's documents that clearly relate to `query`."""
        if not (self.embedder and query.strip() and self.memory.has_documents()):
            return []
        try:
            hits = self.docs.search(query, k=DOC_PASSAGES)
        except Exception:
            return []
        return [h for h in hits if h["score"] >= DOC_GATE]

    def build_system_prompt(self, local: bool = True) -> tuple[str, set[int]]:
        """The instructions as they'd be now, and the ids of the facts in them."""
        standing = self.standing_facts()
        facts = "\n".join(f"- {f['text']}" for f in standing) or "- (nothing yet)"
        prompt = PERSONA.format(
            user=self.cfg.user_name,
            device=self.tools.host.device,
            address=self.cfg.address,
            not_name="" if self.cfg.address == self.cfg.user_name else ", never by their first name",
            facts=facts,
        )
        return prompt + (LOCAL_EXTRA if local and self.cloud else ""), {f["id"] for f in standing}

    def system_prompt(self, local: bool = True) -> str:
        """The fixed part of the prompt. For the local brain it stays the same until a
        refresh has been read in the background (see prime)."""
        if not local:
            return self.build_system_prompt(local=False)[0]
        if self._frozen is None:
            self._frozen = self.build_system_prompt()
        return self._frozen[0]

    def context_note(self, query: str) -> str:
        """What changes with each request, sent just ahead of the latest message."""
        parts = ["Now: " + datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")]
        if self.cfg.address != self.cfg.user_name:
            parts.append(f"Address the user as {self.cfg.address}.")
        if hinted := self._hinted_tools(query):
            # A 4B model sometimes answers "Done" without acting. Naming the tool right
            # before the request makes it call it.
            parts.append(f"This request needs the {' or '.join(hinted)} tool: call it once, then reply. "
                         "Never say something is done unless a tool result confirms it.")
        elif needs_tools(query):
            parts.append("If this needs a tool, call it before replying. Never say something is done "
                         "unless a tool result confirms it.")
        else:
            parts.append("This is conversation: answer directly, without tools.")

        in_prompt = self._frozen[1] if self._frozen else {f["id"] for f in self.standing_facts()}
        if extra := [f for f in self.relevant_facts(query) if f["id"] not in in_prompt]:
            parts.append("Facts about the user that may matter here:\n"
                         + "\n".join(f"- {f['text']}" for f in extra))
        if passages := self.document_passages(query):
            parts.append(documents.format_context(passages))
        return "\n\n".join(parts)

    def _hinted_tools(self, text: str) -> list[str]:
        return [t for t in likely_tools(text) if t in self.tools.tools][:2]

    def with_context(self, messages: list[dict], message_id: int | None = None) -> list[dict]:
        """`messages` with the context note just before the latest one. The note is
        remembered so later requests replay it exactly (it isn't saved)."""
        *earlier, last = messages
        note = self.context_note(last["content"])
        if message_id is not None:
            self._notes[message_id] = note
        return [*earlier, {"role": "system", "content": note}, last]

    def _start_base(self) -> int:
        """Where the window starts after a restart: the last few messages, if recent."""
        cutoff = time.time() - HISTORY_MAX_AGE
        rows = self.memory.recent_messages(HISTORY_KEEP)
        recent = [r for r in rows if r["ts"] >= cutoff and r.get("trace") != "legacy"]
        if recent:
            return recent[0]["id"] - 1
        return rows[-1]["id"] if rows else 0

    def _rows(self, base: int) -> list[dict]:
        rows = [r for r in self.memory.messages_after(base) if r.get("trace") != "legacy"]
        while rows and rows[0]["role"] != "user":
            rows.pop(0)
        return rows

    def history(self, base: int | None = None) -> list[dict]:
        """The conversation so far exactly as the model saw it: opener, notes, tool calls and all."""
        if base is None:
            if self._history_base is None:
                self._history_base = self._start_base()
            base = self._history_base
        msgs: list[dict] = [{"role": "assistant", "content": OPENER}]
        for r in self._rows(base):
            if r["role"] == "user":
                if msgs[-1]["role"] == "user":  # a turn that never got a reply
                    msgs[-1]["content"] += "\n\n" + r["content"]
                    continue
                if r["id"] in self._notes:
                    msgs.append({"role": "system", "content": self._notes[r["id"]]})
                msgs.append({"role": "user", "content": r["content"]})
            else:
                msgs.extend(json.loads(r["trace"]) if r.get("trace") else [])
                msgs.append({"role": "assistant", "content": r["content"]})
        return msgs

    def _trimmed_base(self) -> int | None:
        """A new, shorter window start if the history has grown past its budget."""
        if self._history_base is None:
            return None
        rows = self._rows(self._history_base)
        size = sum(len(r["content"]) + len(r.get("trace") or "") + len(self._notes.get(r["id"], ""))
                   for r in rows)
        if size <= HISTORY_BUDGET or len(rows) <= HISTORY_KEEP:
            return None
        keep = rows[-HISTORY_KEEP:]
        while keep and keep[0]["role"] != "user":
            keep.pop(0)
        return keep[0]["id"] - 1 if keep else rows[-1]["id"]

    def prime(self, force: bool = False) -> bool:
        """Read ahead, in the background, the prompts the next requests will start with.

        At start-up (force) that's the current window; later, only when the history has
        grown long enough to trim: the trimmed window (with refreshed facts) is read
        first, and only then used, so no request waits for it.
        """
        new_base = self._history_base if force else self._trimmed_base()
        if new_base is None and not force:
            return False
        with self._prime_lock:
            if new_base is None:
                new_base = self._history_base = self._start_base()
            fresh = self.build_system_prompt()
            msgs = [{"role": "system", "content": fresh[0]}, *self.history(base=new_base)]
            try:
                # Ending on VEGA's last reply (or the opener), the model would continue it;
                # the next real request starts exactly like this, so it reads only what's new.
                self.local.chat(model=self.cfg.local_model, keep_alive=self.cfg.keep_alive, think=False,
                                messages=msgs, tools=self.tools.schemas(),
                                options={"num_predict": 1, "num_ctx": self.cfg.num_ctx})
            except Exception:
                return False
            self._notes = {k: v for k, v in self._notes.items() if k > new_base}
            self._frozen, self._history_base = fresh, new_base
            return True

    def prime_in_background(self) -> None:
        threading.Thread(target=self.prime, daemon=True, name="vega-prime").start()

    def status(self) -> dict:
        return {
            "local_model": self.cfg.local_model,
            "cloud_model": self.cloud.label if self.cloud else None,
            "user_name": self.cfg.user_name,
        }

    def warm_up(self) -> None:
        """Load the chat and embedding models so the first reply is fast, and embed any new facts."""
        self.local.generate(model=self.cfg.local_model, prompt="", keep_alive=self.cfg.keep_alive,
                            options={"num_ctx": self.cfg.num_ctx})
        try:
            # Read the instructions, tools and recent history now, so the first reply
            # only has to read the new message.
            self.prime(force=True)
        except Exception:
            pass
        try:
            if self.embedder:
                self.embedder.embed(["warm up"], kind="query")
            self.embed_missing_facts()
        except Exception:
            pass  # the embedding model may not be pulled yet; facts fall back to newest-first

    # ---- main entry --------------------------------------------------------
    def respond(self, text: str, preface: str = "") -> Iterator[dict]:
        """Answer `text`. A `preface` (e.g. the morning briefing) is said first, before the reply."""
        r = route(text, cloud_available=self.cloud is not None)
        if not r.text:
            return
        message_id = self.memory.add_message("user", r.text)
        messages = self.with_context(self.history(), message_id)

        if r.target == "cloud":
            yield {"type": "route", "target": "cloud", "reason": r.reason, "model": self.cloud.label}
            if preface:
                yield {"type": "token", "text": preface + "\n\n"}
            reply, used, trace = yield from self._cloud(messages)
        else:
            yield {"type": "route", "target": "local", "reason": r.reason, "model": self.cfg.local_model}
            if preface:
                yield {"type": "token", "text": preface + "\n\n"}
            reply, used, trace = yield from self._local(messages)

        if preface:
            reply = f"{preface}\n\n{reply}"
        reason = r.reason
        if used != r.target:
            reason = "escalated by local brain" if used == "cloud" else "cloud fallback"
        self.memory.add_message("assistant", reply, route=used, reason=reason,
                                trace=json.dumps(trace) if trace else None)
        yield {"type": "done", "route": used, "text": reply}
        if used == "local":
            self.prime_in_background()

    # ---- brains ------------------------------------------------------------
    def _cloud(self, messages: list[dict]):
        reply = ""
        try:
            for piece in self.cloud.stream(self.system_prompt(local=False), for_cloud(messages)):
                reply += piece
                yield {"type": "token", "text": piece}
            return reply, "cloud", None
        except Exception as e:
            yield {"type": "error", "message": f"Cloud unavailable ({type(e).__name__}); answering locally."}
            yield {"type": "route", "target": "local", "reason": "cloud fallback", "model": self.cfg.local_model}
            return (yield from self._local(messages))

    def _local(self, messages: list[dict]):
        tools = self.tools.schemas()  # always all of them: a changing list would be re-read every time
        hinted = self._hinted_tools(messages[-1]["content"])
        msgs = [{"role": "system", "content": self.system_prompt()}, *messages]
        reply = ""
        trace: list[dict] = []  # tool calls and results, saved with the reply
        # When the request clearly needs a tool, hold the reply back until one has run:
        # if the model answers without calling it, that answer is never shown or spoken
        # and it's asked again, naming the tool.
        asked_again = False
        done_calls: dict[str, str] = {}  # call -> result, to stop the model repeating itself
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                content, calls = "", []
                holding = bool(hinted) and not trace
                for chunk in self.local.chat(
                    model=self.cfg.local_model, messages=msgs,
                    tools=tools, think=False, stream=True, keep_alive=self.cfg.keep_alive,
                    options={"num_ctx": self.cfg.num_ctx},
                ):
                    if chunk.message.content:
                        content += chunk.message.content
                        if not holding:
                            yield {"type": "token", "text": chunk.message.content}
                    if chunk.message.tool_calls:
                        calls.extend(chunk.message.tool_calls)
                if not calls and holding and not asked_again:
                    asked_again = True
                    msgs.append({"role": "system", "content": NOTHING_CALLED.format(tools=" or ".join(hinted))})
                    continue
                if holding and content:
                    yield {"type": "token", "text": content}
                if not calls:
                    # Text spoken before a tool call is a preamble; the reply is the final answer.
                    return content or reply, "local", trace
                reply = content
                if content:
                    yield {"type": "segment"}

                step = {"role": "assistant", "content": content, "tool_calls": [
                    {"function": {"name": c.function.name, "arguments": dict(c.function.arguments or {})}}
                    for c in calls]}
                msgs.append(step)
                trace.append(step)
                for call in calls:
                    name, args = call.function.name, dict(call.function.arguments or {})
                    if name == ESCALATE:
                        yield {"type": "route", "target": "cloud", "reason": "escalated by local brain",
                               "model": self.cloud.label}
                        task = args.get("task") or messages[-1]["content"]
                        return (yield from self._cloud([*messages[:-1], {"role": "user", "content": task}]))
                    key = json.dumps([name, args], sort_keys=True, default=str)
                    if key in done_calls:
                        # The same call again (a nudge to act can linger in context): don't
                        # do it twice. Say so once; if it keeps on, finish with what happened.
                        if done_calls[key].startswith("Already done"):
                            return f"Done. {done_calls[key].removeprefix('Already done: ')}", "local", trace
                        result = done_calls[key] = f"Already done: {done_calls[key]}"
                        msgs.append({"role": "tool", "content": result + " Don't call it again; reply now.",
                                     "tool_name": name})
                        trace.append(msgs[-1])
                        continue
                    yield {"type": "tool_call", "name": name, "args": args}
                    result = done_calls[key] = self.tools.call(name, args)
                    yield {"type": "tool_result", "name": name, "result": result}
                    msgs.append({"role": "tool", "content": result, "tool_name": name})
                    trace.append(msgs[-1])
            return reply or "I got a bit tangled up in that one. Could you rephrase?", "local", trace
        except ollama.ResponseError as e:
            msg = f"Local model error: {e.error}"
        except ConnectionError:
            msg = "I can't reach Ollama. Is it running? (try: ollama serve)"
        yield {"type": "error", "message": msg}
        return reply or msg, "local", None


def for_cloud(messages: list[dict]) -> list[dict]:
    """The conversation as cloud chat APIs take it: user and assistant turns only, with
    each context note folded into the message it came before."""
    out: list[dict] = []
    note = ""
    for m in messages:
        role, content = m["role"], m.get("content") or ""
        if role == "system":
            note = content
            continue
        if role == "tool" or (role == "assistant" and m.get("tool_calls")):
            continue  # the reply that follows says what came of it
        if role == "user" and note:
            content, note = f"<context>\n{note}\n</context>\n\n{content}", ""
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + content
        elif content:
            out.append({"role": role, "content": content})
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out
