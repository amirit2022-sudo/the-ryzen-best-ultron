"""
System Monitor — background metric checks with voice alert support.
Zero subprocess calls on all platforms — uses ctypes/pynvml/psutil/wmi only.
"""
import ctypes
import platform
import time
from pathlib import Path

import psutil

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"

DEFAULT_THRESHOLDS = {
    "cpu":  90.0,
    "ram":  90.0,
    "temp": 85.0,
    "gpu":  95.0,
    "disk": 92.0,
    "battery": 10.0,
}

_CPU_STREAK = 3

# ── NVML DLL cache (Windows: nvml.dll, Linux: libnvidia-ml.so.1) ─────────────
_nvml_lib: object = None
_nvml_ok:  object = None   # None=untested  True=works  False=unavailable


def _nvml_gpu() -> float:
    """GPU utilisation via NVML — zero subprocess on all platforms."""
    global _nvml_lib, _nvml_ok
    if _nvml_ok is False:
        return -1.0
    try:
        class _Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        if _nvml_lib is None:
            if _OS == "Windows":
                candidates = ("nvml", r"C:\Windows\System32\nvml.dll")
                _load = ctypes.WinDLL
            else:
                candidates = (
                    "libnvidia-ml.so.1",
                    "libnvidia-ml.so",
                    "libnvidia-ml.dylib",
                )
                _load = ctypes.CDLL
            for name in candidates:
                try:
                    lib = _load(name)
                    lib.nvmlInit_v2()
                    _nvml_lib = lib
                    break
                except Exception:
                    continue

        if _nvml_lib is None:
            _nvml_ok = False
            return -1.0

        dev = ctypes.c_void_p()
        _nvml_lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
        u = _Util()
        _nvml_lib.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
        _nvml_ok = True
        return float(u.gpu)
    except Exception:
        _nvml_ok = False
        return -1.0


def _get_gpu_usage() -> float:
    # pynvml — subprocess-free, works everywhere if installed
    try:
        import pynvml  # type: ignore
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        return float(pynvml.nvmlDeviceGetUtilizationRates(h).gpu)
    except Exception:
        pass

    return _nvml_gpu()


def _get_cpu_temp() -> float:
    # psutil — works on Linux; occasionally Windows with proper drivers
    try:
        temps = psutil.sensors_temperatures()
        for name in ["coretemp", "k10temp", "cpu_thermal", "acpitz",
                     "cpu-thermal", "zenpower", "it8688"]:
            if name in temps and temps[name]:
                return temps[name][0].current
        for entries in temps.values():
            if entries:
                return entries[0].current
    except Exception:
        pass

    # Windows: wmi module (pure Python COM, zero subprocess)
    if _OS == "Windows":
        try:
            import wmi  # type: ignore
            w = wmi.WMI(namespace="root/wmi")
            tz = w.MSAcpi_ThermalZoneTemperature()
            if tz:
                return (tz[0].CurrentTemperature / 10.0) - 273.15
        except Exception:
            pass

    return -1.0


def get_system_status() -> dict:
    """Snapshot of current system metrics for the system_status tool."""
    cpu  = psutil.cpu_percent(interval=0.2)
    ram  = psutil.virtual_memory()
    temp = _get_cpu_temp()
    gpu  = _get_gpu_usage()
    try:
        drive = Path.home().drive + "\\" if _OS == "Windows" else "/"
        disk = psutil.disk_usage(drive)
        disk_percent = round(disk.percent, 1)
        disk_free_gb = round(disk.free / 1024 ** 3, 1)
    except Exception:
        disk_percent = disk_free_gb = None
    try:
        battery = psutil.sensors_battery()
        battery_percent = round(float(battery.percent), 1) if battery else None
        battery_plugged = bool(battery.power_plugged) if battery else None
    except Exception:
        battery_percent = battery_plugged = None

    boot_time   = psutil.boot_time()
    uptime_secs = time.time() - boot_time
    uptime_h    = int(uptime_secs // 3600)
    uptime_m    = int((uptime_secs % 3600) // 60)

    return {
        "cpu_percent":   round(cpu, 1),
        "ram_percent":   round(ram.percent, 1),
        "ram_used_gb":   round(ram.used   / 1024 ** 3, 1),
        "ram_total_gb":  round(ram.total  / 1024 ** 3, 1),
        "cpu_temp_c":    round(temp, 1) if temp > 0 else None,
        "gpu_percent":   round(gpu,  1) if gpu  >= 0 else None,
        "disk_percent":  disk_percent,
        "disk_free_gb":  disk_free_gb,
        "battery_percent": battery_percent,
        "battery_plugged": battery_plugged,
        "uptime":        f"{uptime_h}h {uptime_m}m",
        "process_count": len(psutil.pids()),
    }


class SystemMonitor:
    """
    Stateful monitor — each continuing issue is reported once, then re-armed
    only after the metric recovers. Call check() periodically; returns a
    [SYSTEM_ALERT] string or None.
    """

    def __init__(self, thresholds: dict | None = None):
        self.thresholds   = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self._active_alerts: set[str] = set()
        self._cpu_streak  = 0
        self._gpu_streak  = 0

    def _new_issue(self, key: str, active: bool, recovered: bool) -> bool:
        if recovered:
            self._active_alerts.discard(key)
        if active and key not in self._active_alerts:
            self._active_alerts.add(key)
            return True
        return False

    def check(self) -> str | None:
        try:
            cpu  = psutil.cpu_percent(interval=None)
            ram  = psutil.virtual_memory().percent
            temp = _get_cpu_temp()
            gpu  = _get_gpu_usage()
        except Exception:
            return None
        try:
            drive = Path.home().drive + "\\" if _OS == "Windows" else "/"
            disk = psutil.disk_usage(drive)
        except Exception:
            disk = None
        try:
            battery = psutil.sensors_battery()
        except Exception:
            battery = None

        alerts: list[str] = []

        if cpu >= self.thresholds["cpu"]:
            self._cpu_streak += 1
            if self._cpu_streak >= _CPU_STREAK and self._new_issue(
                    "cpu", True, False):
                alerts.append(
                    f"[SYSTEM_ALERT] CPU usage has been critically high ({cpu:.0f}%) "
                    "for several seconds. Warn the user in their language and suggest "
                    "closing heavy applications."
                )
        else:
            self._cpu_streak = 0
            if cpu < self.thresholds["cpu"] - 5:
                self._active_alerts.discard("cpu")

        if self._new_issue("ram", ram >= self.thresholds["ram"],
                           ram < self.thresholds["ram"] - 5):
            alerts.append(
                f"[SYSTEM_ALERT] RAM is at {ram:.0f}% — nearly exhausted. "
                "Warn the user in their language and suggest freeing memory."
            )

        if self._new_issue("temp", temp > 0 and temp >= self.thresholds["temp"],
                           temp > 0 and temp < self.thresholds["temp"] - 5):
            alerts.append(
                f"[SYSTEM_ALERT] CPU temperature is {temp:.0f}°C — above the safe limit. "
                "Warn the user in their language and advise reducing system load "
                "or checking cooling."
            )

        if gpu >= 0 and gpu >= self.thresholds["gpu"]:
            self._gpu_streak += 1
            if self._gpu_streak >= _CPU_STREAK and self._new_issue(
                    "gpu", True, False):
                alerts.append(
                    f"[SYSTEM_ALERT] GPU load has been very high ({gpu:.0f}%) for several checks. "
                    "Briefly inform the user in their language."
                )
        else:
            self._gpu_streak = 0
            if gpu >= 0 and gpu < self.thresholds["gpu"] - 5:
                self._active_alerts.discard("gpu")

        if self._new_issue("disk", disk is not None and disk.percent >= self.thresholds["disk"],
                           disk is not None and disk.percent < self.thresholds["disk"] - 3):
            free_gb = disk.free / 1024 ** 3
            alerts.append(
                f"[SYSTEM_ALERT] System drive storage is nearly full ({disk.percent:.0f}% used, "
                f"{free_gb:.1f} GB free). Warn the user and suggest checking large files; "
                "do not delete anything."
            )

        battery_low = (battery is not None and not battery.power_plugged
                       and battery.percent <= self.thresholds["battery"])
        battery_recovered = (battery is not None and
                             (battery.power_plugged or battery.percent > self.thresholds["battery"] + 5))
        if self._new_issue("battery", battery_low, battery_recovered):
            alerts.append(
                f"[SYSTEM_ALERT] Laptop battery is critically low ({battery.percent:.0f}%) and "
                "the computer is unplugged. Tell the user briefly."
            )

        return " ".join(alerts) if alerts else None
