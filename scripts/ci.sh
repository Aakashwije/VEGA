#!/usr/bin/env bash
# Run the full VEGA CI suite locally (mirrors .github/workflows/ci.yml).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "=== [1/3] Dashboard · Lint, Typecheck, Test, Build & Audit ==="
(
  cd "$ROOT/dashboard"
  npm run lint
  npm run typecheck
  npm run test:ci
  npm run build
  JS_BYTES=$(find dist/assets -name '*.js' -exec cat {} + | wc -c | tr -d ' ')
  echo "JS bundle size: ${JS_BYTES} bytes (budget: 460800)"
  if [ "$JS_BYTES" -gt 460800 ]; then
    echo "ERROR: JS bundle exceeded 450 KB budget" >&2
    exit 1
  fi
  npm audit --audit-level=high
)

echo ""
echo "=== [2/3] Core · Ruff, Bytecode, Pytest & Coverage ==="
PY="$ROOT/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "Creating local .venv and installing core/requirements-dev.txt..."
  python3 -m venv "$ROOT/.venv"
  "$ROOT/.venv/bin/pip" install -q -r "$ROOT/core/requirements-dev.txt"
fi
(
  cd "$ROOT/core"
  "$ROOT/.venv/bin/ruff" check vega tests
  "$PY" -m compileall -q vega
  "$ROOT/.venv/bin/pytest" --cov=vega --cov-report=term-missing --cov-fail-under=55
)

echo ""
echo "=== [3/3] Security · Bandit SAST & pip-audit ==="
(
  cd "$ROOT/core"
  "$ROOT/.venv/bin/bandit" -r vega -ll -ii
  "$ROOT/.venv/bin/pip-audit" -r requirements-dev.txt --progress-spinner off
)

if command -v shellcheck >/dev/null; then
  echo ""
  echo "=== Shell scripts · shellcheck ==="
  shellcheck -S warning "$ROOT"/scripts/*.sh
fi

echo ""
echo "✓ All VEGA CI checks passed!"
