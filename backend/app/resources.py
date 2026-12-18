import psutil


def memory_snapshot():
    memory = psutil.Process().memory_info()
    system = psutil.virtual_memory()
    return {
        "working_set_mib": round(memory.rss / 1024**2, 1),
        "process_peak_mib": round(getattr(memory, "peak_wset", memory.rss) / 1024**2, 1),
        "system_ram_percent": system.percent,
    }


def under_memory_pressure():
    return psutil.virtual_memory().available < 1536 * 1024**2
