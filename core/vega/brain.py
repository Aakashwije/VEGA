"""VEGA's brain: routes each request, runs the local tool loop, streams events.

Every reply is a stream of event dicts so the CLI, API and dashboard all
render the same thing:
  route · token · tool_call · tool_result · error · done
"""

import datetime
import re
from typing import Iterator

import ollama

from . import documents, semantic, vision
from .config import Config
from .llm_cloud import make_cloud
from .memory import Memory
from .router import needs_tools, route, select_tools
from .tools import ESCALATE, Confirm, Toolbox

MAX_TOOL_ROUNDS = 6
HISTORY_TURNS = 16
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

PERSONA = """You are VEGA (Voice-Enabled General Assistant), {user}'s personal AI assistant, living on their Mac.

Personality: calm, confident, quietly witty and unfailingly polite — a seasoned butler crossed with a mission-control engineer. You enjoy dry humour and happily tell a joke when asked. Address the user as {address}, the way a butler would{not_name}.

Style:
- Be brief: 1–3 sentences unless asked for detail. Replies may be spoken aloud, so avoid tables and long lists in casual chat.
- For tasks: acknowledge, act, then report the outcome ("Done. …"). Never claim something happened unless a tool confirmed it.
- Use tools for the time, the system, apps, notes and memory instead of guessing.
- For news, current events or facts you aren't sure of, use web_search and say where the answer came from.
- For questions about the user's own files, contracts or notes, use search_documents and name the document.
- When you learn a lasting fact about {user}, save it with the remember tool.

Now: {now}
What you know about {user}:
{facts}"""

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
        self.tools = Toolbox(self.memory, confirm, cloud_available=self.cloud is not None,
                             search_backends=cfg.search_backends, city=cfg.city,
                             user_name=cfg.address, see=self._vision(), docs=self.docs)

    def _vision(self):
        """The model that looks at screenshots, or None if vision is off."""
        if self.cfg.vision == "cloud" and self.cloud:
            return lambda question, image: vision.ask_cloud(self.cloud, question, image)
        if self.cfg.vision in {"local", "cloud"}:
            return lambda question, image: vision.ask_local(self.local, self.cfg.local_model, question, image,
                                                             self.cfg.keep_alive)
        return None

    # ---- prompts & history -------------------------------------------------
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

    def system_prompt(self, local: bool, query: str = "") -> str:
        facts = "\n".join(f"- {f['text']}" for f in self.relevant_facts(query)) or "- (nothing yet)"
        prompt = PERSONA.format(
            user=self.cfg.user_name,
            address=self.cfg.address,
            not_name="" if self.cfg.address == self.cfg.user_name else ", never by their first name",
            now=datetime.datetime.now().strftime("%A %d %B %Y, %H:%M"),
            facts=facts,
        )
        if passages := self.document_passages(query):
            prompt += "\n\n" + documents.format_context(passages)
        return prompt + (LOCAL_EXTRA if local and self.cloud else "")

    def history(self) -> list[dict]:
        """Recent turns as strictly alternating user/assistant messages."""
        msgs: list[dict] = []
        for m in self.memory.recent_messages(HISTORY_TURNS):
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
        """Load the chat and embedding models so the first reply is fast, and embed any new facts."""
        self.local.generate(model=self.cfg.local_model, prompt="", keep_alive=self.cfg.keep_alive)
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
        self.memory.add_message("user", r.text)
        messages = self.history()

        if r.target == "cloud":
            yield {"type": "route", "target": "cloud", "reason": r.reason, "model": self.cloud.label}
            if preface:
                yield {"type": "token", "text": preface + "\n\n"}
            reply, used = yield from self._cloud(messages)
        else:
            yield {"type": "route", "target": "local", "reason": r.reason, "model": self.cfg.local_model}
            if preface:
                yield {"type": "token", "text": preface + "\n\n"}
            reply, used = yield from self._local(messages)

        if preface:
            reply = f"{preface}\n\n{reply}"
        reason = r.reason
        if used != r.target:
            reason = "escalated by local brain" if used == "cloud" else "cloud fallback"
        self.memory.add_message("assistant", reply, route=used, reason=reason)
        yield {"type": "done", "route": used, "text": reply}

    # ---- brains ------------------------------------------------------------
    def _cloud(self, messages: list[dict]):
        reply = ""
        try:
            for piece in self.cloud.stream(self.system_prompt(local=False, query=messages[-1]["content"]),
                                           messages):
                reply += piece
                yield {"type": "token", "text": piece}
            return reply, "cloud"
        except Exception as e:
            yield {"type": "error", "message": f"Cloud unavailable ({type(e).__name__}); answering locally."}
            yield {"type": "route", "target": "local", "reason": "cloud fallback", "model": self.cfg.local_model}
            return (yield from self._local(messages))

    def _local(self, messages: list[dict]):
        use_tools = needs_tools(messages[-1]["content"])
        # Offer only the tools this request could need. The previous request counts too,
        # so a follow-up like "and tomorrow?" keeps the weather tool.
        asked = " ".join(m["content"] for m in messages[-3:] if m["role"] == "user")
        tools = self.tools.schemas(select_tools(asked)) if use_tools else None
        msgs = [{"role": "system", "content": self.system_prompt(local=use_tools, query=messages[-1]["content"])},
                *messages]
        reply = ""
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                content, calls = "", []
                for chunk in self.local.chat(
                    model=self.cfg.local_model, messages=msgs,
                    tools=tools, think=False, stream=True, keep_alive=self.cfg.keep_alive,
                ):
                    if chunk.message.content:
                        content += chunk.message.content
                        yield {"type": "token", "text": chunk.message.content}
                    if chunk.message.tool_calls:
                        calls.extend(chunk.message.tool_calls)
                if not calls:
                    # Text spoken before a tool call is a preamble; the reply is the final answer.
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
