"""Decides whether a request goes to the local brain or the cloud brain.

Order: explicit override → cheap heuristics → local (which may self-escalate).
"""

import re
from dataclasses import dataclass

DEEP_HINTS = re.compile(
    r"\b(analy[sz]e|architect\w*|design (a|an|the)|debug|refactor|prove|derive|"
    r"strateg\w*|business plan|compare|trade-?offs?|essay|in[- ]depth|step[- ]by[- ]step|"
    r"research|optimi[sz]e|algorithm|schema|itinerary|cover letter|proofread|translat\w*|"
    r"draft (a|an|me|the|my)|review my|explain (how|why)|"
    r"write (me )?(a|an) (\w+ )?(program|script|app|function|essay|story|report|proposal|speech))\b",
    re.IGNORECASE,
)


# Words that suggest the request needs a tool. Small models misuse tools when
# they always see them, and the schemas add ~800 prompt tokens, so chit-chat
# goes without.
TOOL_HINTS = re.compile(
    r"\b(time|date|day|today|tomorrow|open|launch|start|close|quit|kill|battery|disk|storage|cpu|"
    r"memory|ram|system|status|volume|mute|unmute|louder|quieter|sound|audio|run|command|terminal|shell|"
    r"spotify|song|songs|music|play|pause|resume|skip|next|previous|track|album|playlist|"
    r"timer|timers|alarm|countdown|reminder|reminders|remind|remember|forget|note|notes|todo|to-do|"
    r"list|done|finish|website|browser|url|search|file|folder|download|install|app|apps|mac|"
    r"dark|light|theme|appearance|clipboard|paste|copy|screenshot|capture|lock|screen|sleep|notify|"
    r"news|headlines?|latest|current|currently|recent|price|prices|cost|score|scores|won|winner|"
    r"election|stock|stocks|exchange rate|look up|google|wikipedia|web|online|internet|"
    r"weather|rain|raining|temperature|forecast|umbrella|hot|cold|calendar|meeting|meetings|"
    r"schedule|agenda|event|events|appointment|busy|free|brief|briefing|morning|my day|"
    r"see|seeing|look|looking|window|tab|error|read this|this page|on screen|"
    r"document|documents|docs|pdf|pdfs|contract|lease|manual|invoice|report|policy|according to)\b",
    re.IGNORECASE,
)


def needs_tools(text: str) -> bool:
    return bool(TOOL_HINTS.search(text))


def _words(pattern: str) -> re.Pattern:
    return re.compile(rf"\b({pattern})\b", re.IGNORECASE)


# Which tools a request could need, by topic. Every schema the local model sees
# has to be read before it answers (~170 tokens/s on an M2), so sending all of
# them cost ~16 s; a request usually touches one or two topics.
TOOL_GROUPS: list[tuple[re.Pattern, tuple[str, ...]]] = [
    (_words(r"battery|disk|storage|cpu|memory|ram|system|status"), ("system_status",)),
    (_words(r"open|launch|start|close|quit|kill|apps?|website|browser|url|go to"),
     ("open_app", "quit_app", "open_url")),
    (_words(r"volume|mute|unmute|louder|quieter|sound|audio"), ("set_volume", "set_mute", "adjust_volume")),
    (_words(r"spotify|songs?|music|play|pause|resume|skip|next|previous|track|album|playlist"),
     ("spotify_control", "spotify_play")),
    (_words(r"timers?|alarm|countdown|reminders?|remind"), ("set_timer", "list_timers", "add_reminder")),
    (_words(r"dark|light|theme|appearance"), ("set_dark_mode",)),
    (_words(r"clipboard|paste|copy|copied"), ("get_clipboard", "set_clipboard")),
    (_words(r"screenshot|capture|lock|screen|sleep|see|seeing|look|looking|window|tab|error|"
            r"read this|this page"), ("look_at_screen", "take_screenshot", "lock_screen")),
    (_words(r"run|command|terminal|shell|install|download|folder"), ("run_shell",)),
    (_words(r"remember|forget|notes?|todo|to-do|list|done|finish"),
     ("add_note", "list_notes", "complete_note")),
    (_words(r"calendar|meetings?|schedule|agenda|events?|appointments?|busy|free|brief|briefing|"
            r"morning|my day|today|tomorrow"), ("calendar", "daily_briefing")),
    (_words(r"weather|rain|raining|temperature|forecast|umbrella|hot|cold|brief|briefing|morning"),
     ("weather",)),
    (_words(r"documents?|docs|pdfs?|contract|lease|manual|invoice|report|policy|according to|file"),
     ("search_documents", "add_document")),
    (_words(r"news|headlines?|latest|current|currently|recent|prices?|cost|scores?|won|winner|"
            r"election|stocks?|exchange rate|look up|google|wikipedia|web|online|internet|search|"
            r"website|url|page"), ("web_search", "read_webpage")),
]

# Cheap, broadly useful and safe to offer with anything else.
ALWAYS_TOOLS = ("get_datetime", "remember", "escalate_to_expert")


def select_tools(text: str) -> set[str]:
    """Names of the tools worth offering for `text` (only meaningful when needs_tools(text))."""
    names = set(ALWAYS_TOOLS)
    for pattern, group in TOOL_GROUPS:
        if pattern.search(text):
            names.update(group)
    return names


@dataclass
class Route:
    target: str  # local | cloud
    reason: str
    text: str    # message with any override prefix stripped


def route(text: str, cloud_available: bool) -> Route:
    stripped = text.strip()
    lower = stripped.lower()

    if lower.startswith("/local"):
        return Route("local", "forced local", stripped[6:].strip())
    if lower.startswith("/think"):
        if cloud_available:
            return Route("cloud", "forced cloud", stripped[6:].strip())
        return Route("local", "no cloud configured", stripped[6:].strip())

    if not cloud_available:
        return Route("local", "no cloud configured", stripped)
    if "```" in stripped or len(stripped) > 900:
        return Route("cloud", "long input or code", stripped)
    if DEEP_HINTS.search(stripped) and len(stripped.split()) >= 6:
        return Route("cloud", "complex request", stripped)
    return Route("local", "everyday request", stripped)
