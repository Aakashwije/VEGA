"""`python -m vega voice-setup`: download the voice models (about 270 MB)."""

import shutil
import ssl
import sys
import urllib.request

import certifi

from ..config import load_config
from .tts import KOKORO_FILES

KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def _download(url: str, dest) -> None:
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS download URL: {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    # python.org builds of Python ship without CA certificates; use certifi's.
    ctx = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(url, context=ctx) as r, open(tmp, "wb") as f:  # nosec B310
        total = int(r.headers.get("Content-Length", 0))
        done = 0
        while chunk := r.read(1 << 16):
            f.write(chunk)
            done += len(chunk)
            if total:
                sys.stdout.write(f"\r    {dest.name}: {done * 100 // total}% of {total >> 20} MB")
                sys.stdout.flush()
    tmp.rename(dest)
    print()


def main() -> None:
    cfg = load_config()
    kdir = cfg.models_dir / "kokoro"
    kdir.mkdir(parents=True, exist_ok=True)

    free_mb = shutil.disk_usage(kdir).free >> 20
    if free_mb < 600:
        print(f"  Only {free_mb} MB of disk free; voice models need about 300 MB plus headroom.")
        print("  Free some space first, or set VEGA_TTS=say to use the built-in system voice.")
        sys.exit(1)

    print("\n  ✦ VEGA voice setup\n")
    print("  1/2 Voice (Kokoro)")
    for name in KOKORO_FILES:
        if (kdir / name).exists():
            print(f"    {name}: already downloaded")
        else:
            _download(KOKORO_URL + name, kdir / name)

    print(f"  2/2 Speech recognition (Whisper {cfg.stt_model})")
    from .stt import STT

    STT(cfg.stt_model, cfg.models_dir, cfg.stt_device)
    print("    ready")

    print("\n  Done. Restart VEGA Core to use the new voice.\n")


if __name__ == "__main__":
    main()
