"""The hardware check for local AI (PLAN.md §8.2): what this computer can run, said
honestly. Measured with nothing to install: memory and free disk everywhere, Apple
Silicon's shared memory, NVIDIA graphics memory through nvidia-smi. For any other
graphics card the truth comes later from Ollama, after *Test this model*.

Below the minimum, local AI is not recommended and no weaker model is offered: the
smallest models fail at placing citations (decided 2026-12-13: 16 GB of memory and
10 GB of free disk)."""

from __future__ import annotations

from dataclasses import dataclass, field

from sciribe.core.text import tx

GB = 1024**3
MIN_MEMORY_GB = 16
MIN_DISK_GB = 10
LARGE_MEMORY_GB = 32
LARGE_GPU_GB = 24

CAVEAT = tx("hardware.local_models_are_less_capable")


@dataclass
class Gpu:
    name: str
    memory_bytes: int


@dataclass
class Hardware:
    memory_bytes: int | None
    free_disk_bytes: int | None
    chip: str = ""  # for example "Apple M3 Pro"
    shared_memory: bool = False  # Apple Silicon: the graphics use the same memory
    gpus: list[Gpu] = field(default_factory=list)
    gpu_checked: bool = False  # nvidia-smi was looked for (Windows and Linux)

    @property
    def memory_gb(self) -> float | None:
        return self.memory_bytes / GB if self.memory_bytes else None

    @property
    def disk_gb(self) -> float | None:
        return self.free_disk_bytes / GB if self.free_disk_bytes is not None else None

    @property
    def gpu_gb(self) -> float:
        return max((g.memory_bytes for g in self.gpus), default=0) / GB

    def lines(self) -> list[tuple[str, str]]:
        """What was measured, as (label, value) rows."""
        rows = []
        memory = f"{self.memory_gb:.0f} GB" if self.memory_gb else tx("hardware.unknown")
        if self.chip and self.shared_memory:
            memory += tx("hardware.shared_with_the_graphics", chip=self.chip)
        elif self.chip:
            memory += f" ({self.chip})"
        rows.append(("Memory", memory))
        if self.gpus:
            cards = ", ".join(f"{g.name}, {g.memory_bytes / GB:.0f} GB" for g in self.gpus)
            rows.append(("Graphics", cards))
        elif self.gpu_checked:
            rows.append((tx("hardware.graphics"), tx("hardware.no_nvidia_gpu_detected")))
        disk = f"{self.disk_gb:.0f} GB" if self.disk_gb is not None else tx("hardware.unknown")
        rows.append((tx("hardware.free_disk"), tx("hardware.where_ollama_keeps_models", disk=disk)))
        return rows


@dataclass
class Verdict:
    level: str  # "below", "medium" or "large"
    text: str

    @property
    def local_ok(self) -> bool:
        return self.level != "below"


def verdict(hw: Hardware) -> Verdict:
    """The honest verdict from PLAN.md §8.2's table."""
    memory, disk = hw.memory_gb, hw.disk_gb
    if memory is not None and memory < MIN_MEMORY_GB - 0.5:
        return Verdict(
            "below",
            tx("hardware.local_ai_needs_memory", need=MIN_MEMORY_GB, have=f"{memory:.0f}"),
        )
    if disk is not None and disk < MIN_DISK_GB:
        return Verdict(
            "below",
            tx("hardware.local_ai_needs_disk", need=MIN_DISK_GB, have=f"{disk:.0f}"),
        )
    if (memory is not None and memory >= LARGE_MEMORY_GB) or hw.gpu_gb >= LARGE_GPU_GB:
        return Verdict(
            "large",
            tx("hardware.large_models_up_to_about"),
        )
    return Verdict("medium", tx("hardware.medium_models_8_14b_run"))


def gpu_text(share: float | None) -> str:
    """How much of a loaded model Ollama runs on the graphics chip."""
    if share is None:
        return ""
    if share >= 0.99:
        return tx("hardware.runs_fully_on_the_graphics")
    if share <= 0.01:
        return tx("hardware.runs_on_the_processor_only")
    return f"Only {share:.0%} fits on the graphics chip, so it runs slower."
