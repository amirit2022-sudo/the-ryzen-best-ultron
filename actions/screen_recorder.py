"""
Screen recording action module for JARVIS.

Supports starting, stopping, and checking the status of screen recording sessions
using mss for screen capture and imageio or cv2 VideoWriter, saving output
files to Pictures/JARVIS_Recordings and supporting background thread execution
with player notifications and sensor status registration.
"""
from __future__ import annotations

import datetime
import os
import threading
import time
from pathlib import Path
from typing import Any

from core import outcome, sensors
from core.lazyimport import LazyModule, installed

_CV2 = installed("cv2")
cv2 = LazyModule("cv2")

try:
    import mss
    _MSS = True
except ImportError:
    _MSS = False

try:
    import imageio.v3 as iio
    _IMAGEIO = True
except ImportError:
    _IMAGEIO = False


_active_recorder: ScreenRecorderSession | None = None
_recorder_lock = threading.Lock()


def _recordings_dir() -> Path:
    base = Path.home() / "Pictures"
    target = base / "JARVIS_Recordings"
    target.mkdir(parents=True, exist_ok=True)
    return target


class ScreenRecorderSession:
    def __init__(self, fps: int = 15, player: Any = None):
        self.fps = max(1, min(30, int(fps)))
        self.player = player
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.output_path: Path | None = None
        self.start_time: float = 0.0
        self.frames_recorded: int = 0
        self.error: str | None = None

    def start(self) -> Path:
        if not _MSS:
            raise RuntimeError("mss is not installed. Run: pip install mss")
        if not (_CV2 or _IMAGEIO):
            raise RuntimeError("opencv-python or imageio is required for screen recording.")

        target_dir = _recordings_dir()
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.output_path = target_dir / f"recording-{stamp}.mp4"

        self._stop_event.clear()
        self.start_time = time.monotonic()
        self.frames_recorded = 0

        self._thread = threading.Thread(
            target=self._record_loop,
            name="jarvis-screen-recorder",
            daemon=True,
        )
        self._thread.start()
        # Don't tell the user recording started until capture and the video
        # writer are both actually ready. Device/codec errors used to arrive
        # asynchronously after the tool had already reported success.
        if not self._ready_event.wait(timeout=8.0):
            self._stop_event.set()
            self._thread.join(timeout=2.0)
            raise RuntimeError("Screen recorder initialization timed out.")
        if self.error:
            self._thread.join(timeout=2.0)
            raise RuntimeError(self.error)
        return self.output_path

    def stop(self) -> dict[str, Any]:
        if self._thread is not None and self._thread.is_alive():
            self._stop_event.set()
            self._thread.join(timeout=5.0)

        duration = time.monotonic() - self.start_time if self.start_time else 0.0
        path = str(self.output_path) if self.output_path else ""
        return {
            "path": path,
            "duration_seconds": round(duration, 1),
            "frames": self.frames_recorded,
            "error": self.error,
        }

    def status(self) -> dict[str, Any]:
        is_running = self._thread is not None and self._thread.is_alive()
        duration = time.monotonic() - self.start_time if is_running and self.start_time else 0.0
        return {
            "recording": is_running,
            "path": str(self.output_path) if self.output_path else "",
            "duration_seconds": round(duration, 1),
            "frames": self.frames_recorded,
        }

    def _record_loop(self) -> None:
        period = 1.0 / float(self.fps)
        writer = None
        sct = None

        try:
            sct = mss.mss()
            monitor = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            width = monitor["width"]
            height = monitor["height"]

            # Ensure even dimensions for video codecs like mp4v/h264
            width = width - (width % 2)
            height = height - (height % 2)

            # Try OpenCV VideoWriter first if available
            if _CV2:
                try:
                    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                    writer = cv2.VideoWriter(str(self.output_path), fourcc, float(self.fps), (width, height))
                    if not writer.isOpened():
                        writer = None
                except Exception:
                    writer = None

            # Fallback to imageio if cv2 writer failed or unavailable
            imageio_writer = None
            if writer is None and _IMAGEIO:
                try:
                    imageio_writer = iio.imopen(str(self.output_path), "w", plugin="pyav", format="mp4")
                except Exception:
                    imageio_writer = None

            if writer is None and imageio_writer is None:
                raise RuntimeError("Could not initialize video writer (OpenCV or imageio required).")

            self._ready_event.set()

            next_frame_time = time.monotonic()
            while not self._stop_event.is_set():
                now = time.monotonic()
                if now < next_frame_time:
                    time.sleep(min(0.01, next_frame_time - now))
                    continue
                next_frame_time += period

                try:
                    shot = sct.grab(monitor)
                    import numpy as np
                    frame = np.frombuffer(shot.rgb, dtype=np.uint8).reshape((shot.height, shot.width, 3))

                    if frame.shape[0] != height or frame.shape[1] != width:
                        frame = frame[:height, :width]

                    if writer is not None:
                        bgr_frame = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                        writer.write(bgr_frame)
                    elif imageio_writer is not None:
                        imageio_writer.write_frame(frame)

                    self.frames_recorded += 1
                except Exception as frame_err:
                    print(f"[ScreenRecorder] Frame capture error: {frame_err}")

            if writer is not None:
                writer.release()
            if imageio_writer is not None:
                try:
                    imageio_writer.close()
                except Exception:
                    pass

        except Exception as exc:
            self.error = str(exc)
            self._ready_event.set()
            print(f"[ScreenRecorder] Error during recording: {exc}")
            sensors.stop("screen_recorder")
            if self.player:
                try:
                    self.player.write_log(f"ERR: Screen recording failed — {exc}")
                except Exception:
                    pass
        finally:
            self._ready_event.set()
            if sct is not None:
                try:
                    sct.close()
                except Exception:
                    pass


def screen_recorder(parameters: dict[str, Any], player: Any = None) -> str:
    global _active_recorder
    params = parameters or {}
    action = str(params.get("action") or "status").strip().lower()

    with _recorder_lock:
        if action == "start":
            if _active_recorder is not None and _active_recorder.status()["recording"]:
                return "Screen recording is already in progress."

            fps = params.get("fps", 15)
            try:
                fps_val = int(fps)
            except (TypeError, ValueError):
                fps_val = 15

            try:
                recorder = ScreenRecorderSession(fps=fps_val, player=player)
                path = recorder.start()
                _active_recorder = recorder
                sensors.start("screen_recorder", "screen", stop=lambda: screen_recorder({"action": "stop"}, player=player))
            except Exception as exc:
                sensors.stop("screen_recorder")
                if player:
                    try:
                        player.write_log(f"ERR: Screen recording failed — {exc}")
                    except Exception:
                        pass
                return outcome.failed("screen_recorder", str(exc))

            if player:
                try:
                    player.write_log(f"SYS: Screen recording started → {path.name}")
                except Exception:
                    pass

            return outcome.started(
                "screen_recorder",
                path=str(path),
                fps=recorder.fps,
                note="Screen recording started. Tell the user it is under way.",
            )

        if action == "stop":
            if _active_recorder is None or not _active_recorder.status()["recording"]:
                sensors.stop("screen_recorder")
                return "No screen recording is currently active."

            recorder = _active_recorder
            _active_recorder = None
            stats = recorder.stop()
            sensors.stop("screen_recorder")

            path = stats["path"]
            duration = stats["duration_seconds"]
            frames = stats["frames"]
            err = stats["error"]

            if err:
                if player:
                    try:
                        player.write_log(f"ERR: Screen recording failed — {err}")
                    except Exception:
                        pass
                return outcome.failed("screen_recorder", f"Recording stopped with error: {err}")

            if player:
                try:
                    player.write_log(f"SYS: Screen recording saved → {path} ({duration}s)")
                except Exception:
                    pass

            return outcome.done(
                "screen_recorder",
                path=path,
                duration_seconds=duration,
                frames=frames,
                note=f"Screen recording saved successfully to {path}.",
            )

        if action == "status":
            if _active_recorder is None or not _active_recorder.status()["recording"]:
                return "Screen recorder is idle. No recording has been started."

            st = _active_recorder.status()
            return f"Screen recording is active: {st['duration_seconds']}s elapsed, saved to {st['path']}."

        return outcome.failed("screen_recorder", f"Unknown action '{action}'. Choose start, stop, or status.")


TOOL = {
    "name": "screen_recorder",
    "description": (
        "Record the computer screen to an MP4 video file saved in Pictures/JARVIS_Recordings. "
        "Actions: start (begin recording in the background), stop (stop recording and return file path), "
        "status (check whether recording is active)."
    ),
    "brief": "Record screen activity to video: start, stop, status.",
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["start", "stop", "status"],
                "description": "Action to perform: start, stop, or status.",
            },
            "fps": {
                "type": "INTEGER",
                "description": "Frames per second for recording (default 15, max 30).",
                "minimum": 1,
                "maximum": 30,
            },
        },
        "required": ["action"],
    },
    "handler": screen_recorder,
}
