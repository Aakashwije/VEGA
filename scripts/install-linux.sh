#!/usr/bin/env bash
# Install VEGA on Ubuntu (22.04 or newer) or an NVIDIA Jetson running JetPack 6.
#
#   ./scripts/install-linux.sh              # everything, asks before each sudo step
#   ./scripts/install-linux.sh --yes        # don't ask
#   ./scripts/install-linux.sh --kiosk      # also open the dashboard full screen at login
#   ./scripts/install-linux.sh --max-power  # Jetson: switch to the MAXN SUPER power mode
#   ./scripts/install-linux.sh --headless   # no desktop: run Core at boot, without a login
#   ./scripts/install-linux.sh --uninstall  # remove the service and launchers (keeps data/ and models)
#
# Safe to run again: each step skips what's already done.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$ROOT/.venv"
TOOLS="$ROOT/data/tools"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"
NODE_MAJOR=22

YES=0 KIOSK=0 MAX_POWER=0 HEADLESS=0 MODELS=1 SERVICE=1 UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --yes|-y) YES=1 ;;
    --kiosk) KIOSK=1 ;;
    --max-power) MAX_POWER=1 ;;
    --headless) HEADLESS=1 ;;
    --no-models) MODELS=0 ;;
    --no-service) SERVICE=0 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
warn() { printf '  \033[33m! %s\033[0m\n' "$*"; }
ask() {
  [ "$YES" = 1 ] && return 0
  read -r -p "  $1 [Y/n] " reply
  [[ -z "$reply" || "$reply" =~ ^[Yy] ]]
}

if [ "$(uname -s)" != "Linux" ]; then
  echo "This installer is for Linux. On a Mac, see mac/README.md." >&2
  exit 1
fi

# ---- uninstall -----------------------------------------------------------------------
if [ "$UNINSTALL" = 1 ]; then
  bold "Removing VEGA's service and launchers"
  systemctl --user disable --now vega.service 2>/dev/null || true
  rm -f "$UNIT_DIR/vega.service" "$APPS_DIR/vega.desktop" "$AUTOSTART_DIR/vega-kiosk.desktop"
  systemctl --user daemon-reload 2>/dev/null || true
  info "Done. Your data/, models, .venv and Ollama are untouched."
  exit 0
fi

# ---- what is this machine? ------------------------------------------------------------
ARCH="$(uname -m)"
JETSON=0
MODEL=""
if [ -f /etc/nv_tegra_release ] || grep -qi jetson /proc/device-tree/model 2>/dev/null; then
  JETSON=1
  MODEL="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || echo 'NVIDIA Jetson')"
fi
. /etc/os-release 2>/dev/null || true

bold "✦ VEGA for Linux"
info "System    ${PRETTY_NAME:-Linux} ($ARCH)"
[ "$JETSON" = 1 ] && info "Board     $MODEL ($(head -n1 /etc/nv_tegra_release 2>/dev/null | cut -d, -f1-2 | tr -d '#'))"
info "Folder    $ROOT"

# ---- 1. system packages -------------------------------------------------------------
bold "1/7 System packages"
PKGS=(
  python3-venv python3-dev curl ca-certificates git
  libportaudio2                     # microphone and speaker (sounddevice)
  espeak-ng                         # fallback voice
  pulseaudio-utils alsa-utils       # volume: pactl / amixer (PipeWire's wpctl is used when present)
  playerctl                         # music control for Spotify or any MPRIS player
  libnotify-bin                     # notifications
  xclip wl-clipboard                # clipboard on X11 and Wayland
  gnome-screenshot                  # screenshots and screen vision
  xdg-utils
)
missing=()
for p in "${PKGS[@]}"; do
  dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p")
done
if [ ${#missing[@]} -eq 0 ]; then
  info "All installed."
elif command -v apt-get >/dev/null; then
  info "Needed: ${missing[*]}"
  if ask "Install them with apt (needs sudo)?"; then
    sudo apt-get update -qq
    sudo apt-get install -y -qq "${missing[@]}"
  else
    warn "Skipped. Some features (voice, music, clipboard…) won't be offered until they're installed."
  fi
else
  warn "No apt here: install the equivalents of ${missing[*]} with your package manager."
fi

# ---- 2. Python 3.12+ and the virtualenv -------------------------------------------------
bold "2/7 Python environment"
py_ok() { "$1" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' 2>/dev/null; }
if [ -x "$VENV/bin/python" ] && py_ok "$VENV/bin/python"; then
  info ".venv exists ($("$VENV/bin/python" --version))."
else
  PY=""
  for candidate in python3.13 python3.12 python3; do
    if command -v "$candidate" >/dev/null && py_ok "$candidate"; then PY="$candidate"; break; fi
  done
  if [ -n "$PY" ]; then
    info "Using $($PY --version)."
    "$PY" -m venv "$VENV"
  else
    # JetPack 6 is Ubuntu 22.04, which ships Python 3.10: get 3.12 through uv instead.
    info "Python 3.12+ isn't installed (JetPack 6 ships 3.10); getting it with uv."
    if ! command -v uv >/dev/null && [ ! -x "$HOME/.local/bin/uv" ]; then
      curl -LsSf https://astral.sh/uv/install.sh | sh
    fi
    UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
    "$UV" python install 3.12
    "$UV" venv --seed --python 3.12 "$VENV"
  fi
fi
info "Installing VEGA's Python packages (a few minutes the first time)…"
"$VENV/bin/python" -m pip install -q --upgrade pip
"$VENV/bin/python" -m pip install -q -r "$ROOT/core/requirements.txt"
info "Ready."

# ---- 3. .env --------------------------------------------------------------------------
bold "3/7 Settings"
if [ -f "$ROOT/.env" ]; then
  info ".env exists, left as it is."
else
  cp "$ROOT/.env.example" "$ROOT/.env"
  sed -i "s/^VEGA_USER_NAME=.*/VEGA_USER_NAME=${USER^}/" "$ROOT/.env"
  sed -i "s/^VEGA_SAY_VOICE=.*/VEGA_SAY_VOICE=en-gb         # espeak-ng voice/" "$ROOT/.env"
  info "Created .env from .env.example. Edit it to add a cloud model or your city."
fi

# ---- 4. Ollama and the local models ------------------------------------------------------
bold "4/7 Local models (Ollama)"
if command -v ollama >/dev/null; then
  info "Ollama is installed ($(ollama --version 2>/dev/null | tail -n1))."
elif ask "Install Ollama from ollama.com (needs sudo; on a Jetson it picks the JetPack/CUDA build)?"; then
  curl -fsSL https://ollama.com/install.sh | sh
else
  warn "Skipped. VEGA needs Ollama for its local brain."
fi
env_value() { grep -E "^$1=" "$ROOT/.env" | tail -n1 | cut -d= -f2 | awk '{print $1}' || true; }
LOCAL_MODEL="$(env_value VEGA_LOCAL_MODEL)"
EMBED_MODEL="$(env_value VEGA_EMBED_MODEL)"
if [ "$MODELS" = 1 ] && command -v ollama >/dev/null; then
  for _ in $(seq 1 20); do curl -fs http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1; done
  for m in ${LOCAL_MODEL:-qwen3.5:4b} ${EMBED_MODEL:-}; do
    if ollama list 2>/dev/null | awk '{print $1}' | grep -qxF -e "$m" -e "$m:latest"; then
      info "$m: already pulled."
    else
      info "Pulling $m…"
      ollama pull "$m"
    fi
  done
fi

# ---- 5. dashboard ---------------------------------------------------------------------------
bold "5/7 Dashboard"
node_ok() { command -v node >/dev/null && [ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ]; }
NODE_BIN=""
if node_ok; then
  NODE_BIN="$(dirname "$(command -v node)")"
elif [ -x "$TOOLS/node/bin/node" ]; then
  NODE_BIN="$TOOLS/node/bin"
else
  # Ubuntu's own Node is too old; fetch the official LTS build into data/tools (no sudo, checksum checked).
  case "$ARCH" in aarch64|arm64) NARCH=arm64 ;; x86_64) NARCH=x64 ;; *) NARCH="" ;; esac
  if [ -n "$NARCH" ]; then
    info "Fetching Node.js $NODE_MAJOR LTS for building the dashboard…"
    BASE="https://nodejs.org/dist/latest-v$NODE_MAJOR.x"
    SUMS="$(curl -fsSL "$BASE/SHASUMS256.txt")"
    TARBALL="$(echo "$SUMS" | awk '{print $2}' | grep -E "^node-v[0-9.]+-linux-$NARCH\.tar\.xz$" | head -n1)"
    mkdir -p "$TOOLS"
    curl -fsSL "$BASE/$TARBALL" -o "$TOOLS/$TARBALL"
    (cd "$TOOLS" && echo "$SUMS" | grep " $TARBALL\$" | sha256sum -c --quiet -)
    rm -rf "$TOOLS/node" && mkdir -p "$TOOLS/node"
    tar -xJf "$TOOLS/$TARBALL" -C "$TOOLS/node" --strip-components=1
    rm -f "$TOOLS/$TARBALL"
    NODE_BIN="$TOOLS/node/bin"
  fi
fi
if [ -n "$NODE_BIN" ]; then
  (cd "$ROOT/dashboard" && PATH="$NODE_BIN:$PATH" npm ci --no-audit --no-fund --loglevel=error \
     && PATH="$NODE_BIN:$PATH" npm run build --silent)
  info "Built: VEGA Core serves it at http://127.0.0.1:7777"
else
  warn "No Node.js for $ARCH: build the dashboard elsewhere and copy dashboard/dist here."
fi

# ---- 6. voice models --------------------------------------------------------------------------
bold "6/7 Voice"
if [ "$MODELS" = 1 ]; then
  (cd "$ROOT/core" && "$VENV/bin/python" -m vega voice-setup) || warn "Voice setup failed; VEGA will use espeak-ng."
fi

# ---- 7. service, launcher, kiosk ------------------------------------------------------------------
bold "7/7 Start-up"
if [ "$SERVICE" = 1 ]; then
  mkdir -p "$UNIT_DIR"
  if [ "$HEADLESS" = 1 ]; then
    AFTER="network-online.target"; PART=""; WANTED="default.target"
  else
    # Started with the desktop session, so it can reach the display, clipboard and notifications.
    AFTER="graphical-session.target network-online.target"; PART="PartOf=graphical-session.target"
    WANTED="graphical-session.target"
  fi
  cat >"$UNIT_DIR/vega.service" <<EOF
[Unit]
Description=VEGA Core (voice assistant)
After=$AFTER
$PART

[Service]
Type=simple
WorkingDirectory=$ROOT/core
ExecStart=$VENV/bin/python -m vega
Restart=on-failure
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=$WANTED
EOF
  systemctl --user daemon-reload
  systemctl --user enable vega.service >/dev/null 2>&1
  if [ "$HEADLESS" = 1 ]; then
    loginctl enable-linger "$USER" 2>/dev/null || sudo loginctl enable-linger "$USER"
  fi
  systemctl --user restart vega.service || warn "Couldn't start it now; it will start at your next login."
  info "VEGA Core runs as a user service: systemctl --user status vega · journalctl --user -u vega -f"
fi

mkdir -p "$APPS_DIR"
cat >"$APPS_DIR/vega.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=VEGA
Comment=Voice-Enabled General Assistant
Exec=$ROOT/scripts/vega-kiosk.sh --window
Icon=$ROOT/assets/icon.svg
Categories=Utility;
Keywords=assistant;voice;ai;
EOF
info "Added VEGA to your apps menu."

if [ "$KIOSK" = 1 ]; then
  mkdir -p "$AUTOSTART_DIR"
  cat >"$AUTOSTART_DIR/vega-kiosk.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=VEGA Kiosk
Exec=$ROOT/scripts/vega-kiosk.sh
X-GNOME-Autostart-enabled=true
EOF
  info "The dashboard will open full screen when you log in (remove $AUTOSTART_DIR/vega-kiosk.desktop to stop)."
fi

if [ "$JETSON" = 1 ]; then
  bold "Jetson"
  MODE="$(nvpmodel -q 2>/dev/null | sed -n 's/^NV Power Mode: //p')"
  info "Power mode: ${MODE:-unknown}"
  if [ "$MAX_POWER" = 1 ]; then
    ID="$(grep -oP 'ID=\K\d+(?= NAME=MAXN_SUPER)' /etc/nvpmodel.conf 2>/dev/null || true)"
    ID="${ID:-$(grep -oP 'ID=\K\d+(?= NAME=MAXN)' /etc/nvpmodel.conf 2>/dev/null | head -n1 || true)}"
    if [ -n "$ID" ] && ask "Switch to power mode $ID (MAXN SUPER: fastest replies, more heat; needs sudo)?"; then
      sudo nvpmodel -m "$ID" </dev/null || warn "nvpmodel asked for a reboot: reboot, then it's in effect."
    fi
  elif [ "${MODE:-}" != "MAXN_SUPER" ]; then
    info "For faster replies: ./scripts/install-linux.sh --max-power (or sudo nvpmodel -m <MAXN SUPER id>)."
  fi
  info "Speech recognition and the voice run on the CPU. Set VEGA_STT_DEVICE=cuda in .env only if"
  info "CTranslate2 was built with CUDA; Ollama already uses the GPU."
fi

bold "✓ VEGA is installed"
info "Open VEGA from your apps menu, or http://127.0.0.1:7777"
info "Talk to it: click the mic, or turn on \"Hey Vega\" in the dashboard."
