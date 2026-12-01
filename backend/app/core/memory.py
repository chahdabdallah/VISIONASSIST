"""Free-memory checks used to decide when a resident model must be unloaded."""


def available_memory_gb() -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        return psutil.virtual_memory().available / (1024 ** 3)
    except Exception:
        return None


def memory_is_low(threshold_gb: float = 2.5) -> bool:
    """True only when the machine is actually short of RAM.

    Unknown memory state counts as "not low" so models stay resident: reloading
    them for every question is what made answers take minutes.
    """
    available = available_memory_gb()
    return available is not None and available < threshold_gb


def total_memory_gb() -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        return None


# A CPU-only visual model (weights + image encoder) needs ~4.5 GB. Keeping it
# resident is only safe when it cannot starve the vision analyser, speech
# model and backend: below this much free RAM the whole machine swaps and
# even instant detector/OCR answers stall for minutes.
VLM_RESIDENT_MIN_AVAILABLE_GB = 9.0


def vlm_can_stay_resident() -> bool:
    available = available_memory_gb()
    return available is not None and available >= VLM_RESIDENT_MIN_AVAILABLE_GB


def vlm_keep_alive() -> str:
    """Ollama keep_alive for answer requests: release RAM after use when short."""
    return "1h" if vlm_can_stay_resident() else "45s"
