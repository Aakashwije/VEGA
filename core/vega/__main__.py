"""`python -m vega` starts the API server; `python -m vega chat` opens the terminal chat."""

import sys

if len(sys.argv) > 1 and sys.argv[1] == "chat":
    from .cli import main
else:
    from .server import main

main()
