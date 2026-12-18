"""Local double-clap detection and the Windows background wake listener."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

_APP_ROOT = Path(__file__).resolve().parent.parent
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

SAMPLE_RATE = 16000
MIN_CLAP_GAP = 0.18
MAX_CLAP_GAP = 1.0
CLAP_COOLDOWN = 1.5
_MIN_PEAK = 0.10
_MIN_RMS = 0.02
_MIN_CREST_FACTOR = 1.8
_MIN_SPECTRAL_FLATNESS = 0.05


class DoubleClapDetector:
    """Recognize two short, sharp sounds in a limited time window."""

    def __init__(self, on_double_clap: Callable[[], None]):
        self._on_double_clap = on_double_clap
        self._first_clap_at: float | None = None
        self._last_clap_at = 0.0
        self._cooldown_until = 0.0

    def feed(self, frame, now: float | None = None) -> bool:
        """Feed one int16 microphone frame; return True on a double clap."""
        now = time.monotonic() if now is None else float(now)
        if now < self._cooldown_until:
            return False

        if isinstance(frame, (bytes, bytearray)):
            samples = np.frombuffer(frame, dtype=np.int16)
        else:
            samples = np.asarray(frame)

        samples = samples.reshape(-1)
        if not samples.size:
            return False
        samples = samples.astype(np.int32, copy=False)
        peak = float(np.max(np.abs(samples))) / 32768.0
        floating = samples.astype(np.float32)
        rms = float(np.sqrt(np.mean(np.square(floating)))) / 32768.0
        if (peak < _MIN_PEAK or rms < _MIN_RMS
                or peak / max(rms, 1e-6) < _MIN_CREST_FACTOR):
            return False
        spectrum = np.abs(np.fft.rfft(floating))[1:]
        power = np.square(spectrum)
        mean_power = float(np.mean(power))
        flatness = float(np.exp(np.mean(np.log(power + 1e-12)))
                         / max(mean_power, 1e-12))
        if flatness < _MIN_SPECTRAL_FLATNESS:
            return False
        if now - self._last_clap_at < MIN_CLAP_GAP:
            return False

        self._last_clap_at = now
        if self._first_clap_at is not None:
            gap = now - self._first_clap_at
            if MIN_CLAP_GAP <= gap <= MAX_CLAP_GAP:
                self._first_clap_at = None
                self._cooldown_until = now + CLAP_COOLDOWN
                if callable(self._on_double_clap):
                    self._on_double_clap()
                return True
        self._first_clap_at = now
        return False


def _app_root() -> Path:
    return _APP_ROOT


def _pythonw() -> str:
    executable = Path(sys.executable)
    if executable.name.lower() == "python.exe":
        candidate = executable.with_name("pythonw.exe")
        if candidate.exists():
            return str(candidate)
    return str(executable)


def configure_startup(enabled: bool) -> None:
    """Register or remove the local listener in the current user's Run key."""
    if os.name != "nt":
        raise OSError("The background clap listener currently supports Windows only.")

    import winreg

    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run_key, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
        if enabled:
            command = f'"{_pythonw()}" "{Path(__file__).resolve()}"'
            try:
                current = winreg.QueryValueEx(key, "JARVIS_DOUBLE_CLAP")[0]
            except FileNotFoundError:
                current = None
            if current != command:
                winreg.SetValueEx(key, "JARVIS_DOUBLE_CLAP", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "JARVIS_DOUBLE_CLAP")
            except FileNotFoundError:
                pass


def start_background_listener() -> None:
    """Start the hidden listener for this session; it yields while JARVIS runs."""
    if os.name != "nt":
        raise OSError("The background clap listener currently supports Windows only.")

    command = [_pythonw(), str(Path(__file__).resolve())]
    _popen_logged(
        command,
        cwd=str(_app_root()),
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        close_fds=True,
    )


def _log(message: str) -> None:
    try:
        log_path = _log_path()
        with log_path.open("a", encoding="utf-8") as log:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        print(f"[Clap listener] {message}", file=sys.stderr, flush=True)


def _log_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "JARVIS"
    root.mkdir(parents=True, exist_ok=True)
    return root / "clap_listener.log"


def _popen_logged(command: list[str], **kwargs):
    """Keep child diagnostics with the listener log instead of discarding them."""
    with _log_path().open("a", encoding="utf-8") as log:
        return subprocess.Popen(
            command, stdout=log, stderr=subprocess.STDOUT, **kwargs
        )


def _jarvis_is_running() -> bool:
    import psutil

    expected = os.path.normcase(str((_app_root() / "main.py").resolve()))
    for process in psutil.process_iter(["cmdline", "cwd"]):
        try:
            info = process.info
            for arg in info.get("cmdline") or ():
                if Path(arg).name.casefold() != "main.py":
                    continue
                candidate = Path(arg)
                if not candidate.is_absolute():
                    candidate = Path(info.get("cwd") or _app_root()) / candidate
                if os.path.normcase(str(candidate.resolve())) == expected:
                    return True
        except (OSError, psutil.Error):
            continue
    return False


def _listener_mutex():
    if os.name != "nt":
        return None
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = ctypes.c_bool
    handle = kernel32.CreateMutexW(None, False, "Local\\JarvisDoubleClapListener")
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        kernel32.CloseHandle(handle)
        return None
    return handle


def run_background_listener() -> None:
    """Listen only while the main app is absent, then launch it on a double clap."""
    if os.name != "nt":
        return

    try:
        handle = _listener_mutex()
    except Exception as exc:
        _log(f"Could not acquire the listener lock: {exc}")
        return
    if handle is None:
        return

    root = _app_root()
    main_script = root / "main.py"
    try:
        try:
            import sounddevice as sd
            from core.audio_devices import resolve
            from memory.config_manager import get_double_clap_enabled, get_input_device
        except Exception as exc:
            _log(f"Could not load the microphone listener: {exc}")
            return

        _log("Background listener started.")
        while get_double_clap_enabled():
            if _jarvis_is_running():
                time.sleep(0.5)
                continue

            detected = threading.Event()
            detector = DoubleClapDetector(detected.set)

            def callback(indata, _frames, _time_info, _status):
                if detector.feed(indata):
                    detected.set()

            device_name = get_input_device()
            device = resolve(device_name, "input")
            try:
                stream = sd.InputStream(
                    samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                    blocksize=SAMPLE_RATE // 50, device=device, callback=callback,
                )
                with stream:
                    while (get_double_clap_enabled()
                           and not _jarvis_is_running()
                           and not detected.wait(0.2)):
                        pass
            except Exception as exc:
                if device is not None:
                    _log(f"Selected microphone unavailable ({exc}); retrying with the default.")
                    try:
                        stream = sd.InputStream(
                            samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                            blocksize=SAMPLE_RATE // 50, device=None, callback=callback,
                        )
                        with stream:
                            while (get_double_clap_enabled()
                                   and not _jarvis_is_running()
                                   and not detected.wait(0.2)):
                                pass
                    except Exception as fallback_exc:
                        _log(f"Could not open the default microphone: {fallback_exc}")
                        time.sleep(5)
                        continue
                else:
                    _log(f"Could not open the microphone: {exc}")
                    time.sleep(5)
                    continue

            if detected.is_set() and get_double_clap_enabled():
                if _jarvis_is_running():
                    continue
                try:
                    process = _popen_logged(
                        [_pythonw(), str(main_script), "--wake-by-clap"],
                        cwd=str(root),
                        stdin=subprocess.DEVNULL,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        close_fds=True,
                    )
                    deadline = time.monotonic() + 20
                    while time.monotonic() < deadline:
                        if _jarvis_is_running():
                            _log("Double clap detected; JARVIS process started.")
                            break
                        exit_code = process.poll()
                        if exit_code is not None:
                            _log("JARVIS exited before startup after a double clap "
                                 f"(exit code {exit_code}).")
                            break
                        time.sleep(0.25)
                    else:
                        _log("JARVIS did not appear to start within 20 seconds "
                             "after a double clap.")
                    time.sleep(2)
                except OSError as exc:
                    _log(f"Could not launch JARVIS: {exc}")
                    time.sleep(5)
    finally:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_bool
        kernel32.CloseHandle(handle)
        _log("Background listener stopped.")


if __name__ == "__main__":
    run_background_listener()
