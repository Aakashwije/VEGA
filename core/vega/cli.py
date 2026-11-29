"""Terminal chat with VEGA, for development and quick use."""

from rich.console import Console

from .brain import Brain
from .config import load_config

console = Console()

HELP = """[bold]Commands[/]
  /think <msg>   force the cloud brain     /local <msg>  force Qwen
  /memory        what VEGA knows about you /forget <id>  delete a fact
  /clear         clear conversation        /exit         quit"""


def confirm(tool: str, detail: str) -> bool:
    answer = console.input(f"\n[yellow]⚠ VEGA wants to run[/] [bold]{tool}[/] ({detail}). Allow? [y/N] ")
    return answer.strip().lower() in {"y", "yes"}


def main() -> None:
    cfg = load_config()
    brain = Brain(cfg, confirm=confirm)
    s = brain.status()
    console.print(f"\n[bold #7CC4FF]✦ VEGA[/] · local [#7CC4FF]{s['local_model']}[/] · "
                  f"cloud [#FFB86B]{s['cloud_model'] or 'off'}[/]   [dim]/help for commands[/]\n")
    with console.status("[dim]Warming up the local brain…[/]"):
        try:
            brain.warm_up()
        except Exception as e:
            console.print(f"[red]Couldn't load {cfg.local_model}: {e}[/]")

    while True:
        try:
            text = console.input("[bold]You ›[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        cmd = text.split()[0].lower()
        if cmd in {"/exit", "/quit"}:
            break
        if cmd == "/help":
            console.print(HELP)
            continue
        if cmd == "/memory":
            for f in brain.memory.facts():
                console.print(f"  [dim]#{f['id']}[/] {f['text']}")
            continue
        if cmd == "/forget" and len(text.split()) > 1:
            ok = brain.memory.delete_fact(int(text.split()[1]))
            console.print("  Forgotten." if ok else "  No such fact.")
            continue
        if cmd == "/clear":
            brain.memory.clear_messages()
            console.print("  Conversation cleared.")
            continue

        try:
            for ev in brain.respond(text):
                t = ev["type"]
                if t == "route":
                    color = "#FFB86B" if ev["target"] == "cloud" else "#7CC4FF"
                    console.print(f"[{color}]● {ev['target'].upper()}[/] [dim]{ev['model']} · {ev['reason']}[/]")
                    console.print("[bold]VEGA ›[/] ", end="")
                elif t == "token":
                    console.out(ev["text"], end="", highlight=False)
                elif t == "tool_call":
                    console.print(f"\n  [dim]↳ {ev['name']}({ev['args']})[/]", end="")
                elif t == "tool_result":
                    console.print(f" [dim]✓[/]\n[bold]VEGA ›[/] ", end="")
                elif t == "segment":
                    console.print()
                elif t == "retract":
                    console.print(" [dim](retracted: nothing was actually done; retrying)[/]\n[bold]VEGA ›[/] ", end="")
                elif t == "error":
                    console.print(f"\n[red]{ev['message']}[/]")
            console.print("\n")
        except KeyboardInterrupt:
            console.print("\n[dim](interrupted)[/]\n")

    console.print("[dim]Standing by.[/]")


if __name__ == "__main__":
    main()
