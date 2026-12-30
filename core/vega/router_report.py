"""`python -m vega router-report`: how requests were routed, and what to tune.

The router (router.py) is a few regexes. This reads the conversation log and
shows where they were wrong: requests the local brain had to escalate (the
router could have sent them straight to the cloud) and cloud failures.
"""

import sys
import time
from collections import Counter

from rich.console import Console
from rich.table import Table

from .config import load_config
from .memory import Memory
from .router import route


def turns(memory: Memory, days: int) -> list[dict]:
    """Each assistant reply paired with the user message just before it."""
    rows = memory.messages_since(time.time() - days * 86400)
    out, last_user = [], None
    for r in rows:
        if r["role"] == "user":
            last_user = r["content"]
        elif last_user is not None:
            out.append({"ts": r["ts"], "text": last_user, "route": r["route"], "reason": r["reason"]})
            last_user = None
    return out


def summarise(rows: list[dict]) -> dict:
    by = Counter((r["route"] or "?", r["reason"] or "(not recorded)") for r in rows)
    escalated = [r["text"] for r in rows if r["reason"] == "escalated by local brain"]
    return {
        "total": len(rows),
        "by_route_reason": by.most_common(),
        "local": sum(n for (rt, _), n in by.items() if rt == "local"),
        "cloud": sum(n for (rt, _), n in by.items() if rt == "cloud"),
        "escalated": escalated,
        # Escalated requests the deep-hint regex would still miss today.
        "missed_by_router": [t for t in escalated if route(t, cloud_available=True).target == "local"],
        "fallbacks": sum(1 for r in rows if r["reason"] == "cloud fallback"),
    }


def main() -> None:
    days = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 30
    cfg = load_config()
    s = summarise(turns(Memory(cfg.data_dir / "vega.db"), days))
    console = Console()
    console.print(f"\n[bold #7CC4FF]✦ VEGA routing, last {days} days[/]  ·  {s['total']} replies  ·  "
                  f"local {s['local']} · cloud {s['cloud']}\n")
    if not s["total"]:
        console.print("  Nothing logged yet.\n")
        return

    table = Table(show_edge=False, header_style="dim")
    table.add_column("route")
    table.add_column("reason")
    table.add_column("count", justify="right")
    for (rt, reason), n in s["by_route_reason"]:
        table.add_row(rt, reason, str(n))
    console.print(table)

    if s["fallbacks"]:
        console.print(f"\n[#FFB86B]⚠ {s['fallbacks']} cloud request(s) failed and fell back to local.[/] "
                      "Check the API key and network.")
    if s["missed_by_router"]:
        console.print("\n[bold]Escalated by the local brain, but the router still sends these local:[/]")
        for t in s["missed_by_router"][:15]:
            console.print(f"  • {t[:110]}")
        console.print("\n  [dim]Consider adding their key words to DEEP_HINTS in router.py.[/]")
    elif s["escalated"]:
        console.print("\n[dim]Every escalated request would now route to the cloud directly.[/]")
    console.print()
