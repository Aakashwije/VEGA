"""NVIDIA Jetson (Orin Nano Super and friends): Ubuntu plus GPU load, temperatures and the power mode.

JetPack is Ubuntu underneath, so everything else comes from LinuxHost.
"""

from __future__ import annotations

import glob
import re
import time
from pathlib import Path

from . import base
from .linux import LinuxHost, temperatures

TEGRA_RELEASE = Path("/etc/nv_tegra_release")
MODEL_FILE = Path("/proc/device-tree/model")
# Where the integrated GPU reports its load (0–1000), by JetPack release and module.
GPU_LOAD_PATHS = (
    "/sys/devices/platform/bus@0/17000000.gpu/load",   # Orin, JetPack 6
    "/sys/devices/platform/17000000.ga10b/load",       # Orin, JetPack 5
    "/sys/devices/platform/17000000.gv11b/load",       # Xavier
    "/sys/devices/gpu.0/load",                         # Nano, TX2
    "/sys/devices/platform/gpu.0/load",
)


def read_model(path: Path = MODEL_FILE) -> str:
    try:
        return path.read_bytes().rstrip(b"\x00").decode(errors="replace").strip()
    except OSError:
        return ""


def is_jetson(release: Path = TEGRA_RELEASE, model: Path = MODEL_FILE) -> bool:
    return release.exists() or "jetson" in read_model(model).lower()


def short_model(model: str) -> str:
    """'NVIDIA Jetson Orin Nano Engineering Reference Developer Kit Super' → 'Jetson Orin Nano Super'."""
    m = re.search(r"Jetson(?: [A-Z][\w-]*)*?(?= Engineering| Developer| Dev Kit|$)", model)
    name = m.group(0) if m else "Jetson"
    if "super" in model.lower() and "super" not in name.lower():
        name += " Super"
    return name


def jetpack_release(path: Path = TEGRA_RELEASE) -> str:
    """'# R36 (release), REVISION: 4.3, …' → 'L4T R36.4.3'."""
    try:
        text = path.read_text()
    except OSError:
        return ""
    m = re.search(r"R(\d+) \(release\), REVISION: ([\d.]+)", text)
    return f"L4T R{m.group(1)}.{m.group(2)}" if m else ""


def gpu_load(paths: tuple[str, ...] = GPU_LOAD_PATHS) -> float | None:
    candidates = list(paths) + glob.glob("/sys/devices/platform/*/17000000.*/load")
    for p in candidates:
        try:
            return round(int(Path(p).read_text().strip()) / 10, 1)
        except (OSError, ValueError):
            continue
    return None


class JetsonHost(LinuxHost):
    kind = "jetson"
    device = "Jetson"

    def __init__(self) -> None:
        super().__init__()
        self.model = short_model(read_model())
        release = jetpack_release()
        self.os_name = f"{self.os_name} · {release}" if release else self.os_name
        self._power: tuple[float, str] | None = None  # (when read, mode)

    def info(self) -> dict:
        return {**super().info(), "model": self.model}

    def power_mode(self) -> str:
        """nvpmodel's mode name, e.g. MAXN_SUPER or 15W (cached for a minute)."""
        # monotonic() counts from boot, so "never read" can't be a time: right after boot it's < 60.
        if self._power and time.monotonic() - self._power[0] < 60:
            return self._power[1]
        mode = ""
        if base.which("nvpmodel"):
            try:
                out = base.run(["nvpmodel", "-q"], timeout=4).stdout
                m = re.search(r"NV Power Mode:\s*(\S+)", out)
                mode = m.group(1) if m else ""
            except Exception:
                mode = ""
        self._power = (time.monotonic(), mode)
        return mode

    def stats(self) -> dict:
        out = super().stats()
        out["model"] = self.model
        if (load := gpu_load()) is not None:
            out["gpu"] = load
        if mode := self.power_mode():
            out["power_mode"] = mode
        out["temps"] = temperatures()
        return out
