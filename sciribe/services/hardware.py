"""Measuring this computer for local AI (PLAN.md §8.2), with nothing to install."""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys

from sciribe.config.bundle import hidden
from sciribe.core.ai.hardware import Gpu, Hardware
from sciribe.services.models import free_disk_bytes
from sciribe.services.system import total_memory

MAC = sys.platform == "darwin"


def _run(args: list[str]) -> str:
    try:
        done = subprocess.run(  # noqa: S603 - fixed programs, no user input
            args, capture_output=True, text=True, timeout=5, check=False, **hidden()
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def mac_chip() -> str:
    """For example "Apple M3 Pro" (empty when unknown)."""
    return _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip()


def nvidia_gpus() -> list[Gpu]:
    """NVIDIA cards and their memory, through nvidia-smi, which comes with the driver."""
    program = shutil.which("nvidia-smi")
    if not program:
        return []
    out = _run([program, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    gpus = []
    for line in out.splitlines():
        name, _, mib = line.rpartition(",")
        try:
            gpus.append(Gpu(name.strip(), int(float(mib.strip()) * 1024**2)))
        except ValueError:
            continue
    return gpus


def measure() -> Hardware:
    """Memory, free disk and graphics. Blocking (runs small programs): call it off the
    event loop."""
    hw = Hardware(total_memory(), free_disk_bytes())
    if MAC:
        hw.chip = mac_chip()
        hw.shared_memory = platform.machine() == "arm64"
    else:
        hw.gpus = nvidia_gpus()
        hw.gpu_checked = True
    return hw
