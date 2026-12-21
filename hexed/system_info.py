import platform
from pathlib import Path


def snapshot():
    result = {
        "platform": platform.platform(),
        "processor": platform.processor() or "Unavailable",
        "cpu_percent": None,
        "memory_percent": None,
        "memory_available": False,
        "disk_percent": None,
        "disk_available": False,
        "temperature_c": None,
        "temperature_available": False,
        "gpu_percent": None,
        "gpu_available": False,
        "process_count": None,
        "monitoring_library": "psutil",
    }
    try:
        import psutil
    except ImportError:
        result["unavailable_reason"] = "Install psutil to enable supported CPU, memory, disk, and process metrics."
        return result
    result.update({
        "cpu_percent": psutil.cpu_percent(interval=None),
        "memory_percent": psutil.virtual_memory().percent,
        "memory_available": True,
        "disk_percent": psutil.disk_usage(Path.home().anchor or "/").percent,
        "disk_available": True,
        "process_count": len(psutil.pids()),
    })
    try:
        temperatures = psutil.sensors_temperatures()
        readings = [
            item.current for group in (temperatures or {}).values()
            for item in group if item.current is not None
        ]
        if readings:
            result["temperature_c"] = max(readings)
            result["temperature_available"] = True
    except (AttributeError, OSError):
        pass
    result["unavailable_reason"] = None
    return result
