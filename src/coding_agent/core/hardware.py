"""Hardware detection helpers for coding-agent.

Stdlib-only for basic system info. GPU detection uses optional `gpu-detector`
package when installed. No LLM/GTK dependencies.
"""

from __future__ import annotations

import os
import platform
from dataclasses import asdict, dataclass, field
from typing import Any


# Apple Silicon unified memory: report ~70% as realistically usable for model workloads.
_APPLE_UNIFIED_MEMORY_FACTOR = 0.7


@dataclass
class GPUInfo:
    name: str
    vendor: str
    vram_mb: int = 0
    driver: str = ""

    @property
    def vram_gb(self) -> float:
        return self.vram_mb / 1024 if self.vram_mb else 0.0

    @property
    def effective_vram_gb(self) -> float:
        if self.vendor.lower() == "apple":
            return self.vram_gb * _APPLE_UNIFIED_MEMORY_FACTOR
        return self.vram_gb

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["vram_gb"] = round(self.vram_gb, 2)
        d["effective_vram_gb"] = round(self.effective_vram_gb, 2)
        return d


@dataclass
class DetectionResult:
    gpus: list[GPUInfo] = field(default_factory=list)
    error: str | None = None  # None | not_installed | detection_failed

    def __iter__(self):
        return iter(self.gpus)

    def __len__(self):
        return len(self.gpus)

    def __bool__(self):
        return bool(self.gpus)


def detect_gpus() -> DetectionResult:
    try:
        from gpu_detector import detect  # type: ignore
    except Exception:
        return DetectionResult(error="not_installed")

    try:
        raw = detect()
    except Exception:
        return DetectionResult(error="detection_failed")

    gpus = [
        GPUInfo(
            name=getattr(g, "name", None) or "Unknown GPU",
            vendor=getattr(g, "vendor", None) or "Unknown",
            vram_mb=int(getattr(g, "memory_mb", 0) or 0),
            driver=getattr(g, "driver_version", None) or "",
        )
        for g in raw
    ]
    return DetectionResult(gpus=gpus)


def get_cpu_info() -> dict[str, Any]:
    logical = os.cpu_count()
    available = None
    try:
        available = len(os.sched_getaffinity(0))  # Linux
    except Exception:
        available = logical
    return {
        "logical_cores": logical,
        "available_cores": available,
    }


def get_memory_info() -> dict[str, Any]:
    """Best-effort RAM info. Linux uses /proc/meminfo; others may be partial."""
    info: dict[str, Any] = {"total_mb": None, "available_mb": None}
    try:
        page_size = os.sysconf("SC_PAGE_SIZE")
        phys_pages = os.sysconf("SC_PHYS_PAGES")
        avail_pages = os.sysconf("SC_AVPHYS_PAGES")
        if isinstance(page_size, int) and isinstance(phys_pages, int):
            info["total_mb"] = int(page_size * phys_pages / (1024 * 1024))
        if isinstance(page_size, int) and isinstance(avail_pages, int):
            info["available_mb"] = int(page_size * avail_pages / (1024 * 1024))
    except Exception:
        pass

    # Linux /proc/meminfo can provide MemAvailable more accurately.
    try:
        if os.path.exists("/proc/meminfo"):
            meminfo: dict[str, int] = {}
            with open("/proc/meminfo", encoding="utf-8") as f:
                for line in f:
                    if ":" not in line:
                        continue
                    k, v = line.split(":", 1)
                    parts = v.strip().split()
                    if parts and parts[0].isdigit():
                        # kB
                        meminfo[k.strip()] = int(parts[0])
            if "MemTotal" in meminfo:
                info["total_mb"] = int(meminfo["MemTotal"] / 1024)
            if "MemAvailable" in meminfo:
                info["available_mb"] = int(meminfo["MemAvailable"] / 1024)
    except Exception:
        pass
    return info


def get_system_info() -> dict[str, Any]:
    return {
        "platform": platform.system(),
        "platform_release": platform.release(),
        "platform_version": platform.version(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }


def recommend_profile(hw: dict[str, Any]) -> dict[str, Any]:
    """Coarse recommendation for coding-agent usage. Not a model picker."""
    gpus = hw.get("gpus", []) or []
    mem = hw.get("memory", {}) or {}
    total_mb = mem.get("total_mb") or 0
    available_mb = mem.get("available_mb") or 0
    max_vram = 0.0
    for g in gpus:
        try:
            max_vram = max(max_vram, float(g.get("effective_vram_gb") or g.get("vram_gb") or 0.0))
        except Exception:
            pass

    if max_vram >= 16 or total_mb >= 32768:
        profile = "local_or_hybrid"
        reason = "Riittävästi VRAMia/RAMia paikallisille malleille; hybridi fallback silti hyödyllinen."
    elif max_vram >= 8 or total_mb >= 16384:
        profile = "small_local_or_hybrid"
        reason = "Pienet/kvantisoidut paikalliset mallit mahdollisia; pilvi fallback vaikeisiin tehtäviin."
    else:
        profile = "cloud_first"
        reason = "Rajallinen muisti/GPU paikallisille koodimalleille; pilvi tai hyvin pieni paikallinen malli."

    return {
        "profile": profile,
        "reason": reason,
        "notes": [
            "Paikallinen GPU ei kerro kaikkea jos Ollama/endpoint on toisella koneella.",
            "Koodausagentin pullonkaula on usein LLM-latenssi/I/O, ei pelkät CPU-ytimet.",
            "Tarkista mallin todellinen nopeus ja laatu --dry-run-ajolla.",
        ],
        "max_effective_vram_gb": round(max_vram, 2),
        "ram_total_mb": total_mb,
        "ram_available_mb": available_mb,
    }


def collect_hardware_info() -> dict[str, Any]:
    gpus = detect_gpus()
    hw = {
        "system": get_system_info(),
        "cpu": get_cpu_info(),
        "memory": get_memory_info(),
        "gpus": [g.to_dict() for g in gpus.gpus],
        "gpu_detection_error": gpus.error,
    }
    hw["recommendation"] = recommend_profile(hw)
    return hw
