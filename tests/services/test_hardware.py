"""Measuring this computer (PLAN.md §8.2): nvidia-smi's answer read correctly."""

from sciribe.core.ai.hardware import GB
from sciribe.services import hardware


def test_nvidia_smi_parsed(monkeypatch):
    monkeypatch.setattr(hardware.shutil, "which", lambda _: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(
        hardware, "_run", lambda args: "NVIDIA GeForce RTX 4090, 24564\nNVIDIA T4, 15360\n"
    )
    gpus = hardware.nvidia_gpus()
    assert [g.name for g in gpus] == ["NVIDIA GeForce RTX 4090", "NVIDIA T4"]
    assert round(gpus[0].memory_bytes / GB) == 24


def test_no_nvidia_smi(monkeypatch):
    monkeypatch.setattr(hardware.shutil, "which", lambda _: None)
    assert hardware.nvidia_gpus() == []


def test_measure_here():
    hw = hardware.measure()
    assert hw.memory_bytes and hw.free_disk_bytes is not None
