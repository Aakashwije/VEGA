"""Entry points.

python -m vega               start VEGA Core (API, dashboard, voice)
python -m vega chat          terminal chat
python -m vega voice-setup   download the voice models
python -m vega router-report how requests were routed, and what to tune
"""

import sys

command = sys.argv[1] if len(sys.argv) > 1 else "serve"

if command == "chat":
    from .cli import main
elif command == "voice-setup":
    from .voice.setup import main
elif command == "router-report":
    from .router_report import main
else:
    from .server import main

main()
