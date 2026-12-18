"""Transient local prosody features; raw microphone samples are never retained."""
from __future__ import annotations

import math
import threading
from collections import deque

import numpy as np


class VoiceToneAnalyzer:
    """Estimate relative vocal arousal from short PCM frames, not emotion labels."""

    def __init__(self, sample_rate: int = 16000):
        self._sample_rate = int(sample_rate)
        self._lock = threading.Lock()
        self._frames: deque[tuple[float, float]] = deque(maxlen=200)
        self._baseline_rms: float | None = None
        self._baseline_pitch: float | None = None

    def observe(self, samples) -> None:
        frame = np.asarray(samples, dtype=np.float32).reshape(-1)
        if frame.size < 256:
            return
        rms = float(np.sqrt(np.mean(frame * frame)))
        if not math.isfinite(rms) or rms < 160:
            return

        downsampled = frame[::4]
        downsampled = downsampled - float(np.mean(downsampled))
        if downsampled.size < 64:
            return
        correlation = np.correlate(downsampled, downsampled, mode="full")
        correlation = correlation[downsampled.size - 1:]
        if correlation[0] <= 0:
            return

        reduced_rate = self._sample_rate / 4.0
        min_lag = max(1, int(reduced_rate / 400.0))
        max_lag = min(len(correlation) - 1,
                      int(reduced_rate / 70.0))
        if max_lag <= min_lag:
            return
        lag = min_lag + int(np.argmax(correlation[min_lag:max_lag + 1]))
        clarity = float(correlation[lag] / correlation[0])
        pitch = reduced_rate / lag if clarity >= 0.30 else 0.0
        with self._lock:
            self._frames.append((rms, pitch))

    def snapshot(self) -> dict | None:
        with self._lock:
            frames = list(self._frames)
            baseline_rms = self._baseline_rms
            baseline_pitch = self._baseline_pitch
        return self._estimate(frames, baseline_rms, baseline_pitch)

    def consume(self) -> dict | None:
        with self._lock:
            frames = list(self._frames)
            self._frames.clear()
            baseline_rms = self._baseline_rms
            baseline_pitch = self._baseline_pitch
        estimate = self._estimate(frames, baseline_rms, baseline_pitch)
        if estimate is None:
            return None

        with self._lock:
            alpha = 0.08
            rms = estimate["volume_rms"]
            pitch = estimate["pitch_hz"]
            self._baseline_rms = (
                rms if self._baseline_rms is None
                else (1.0 - alpha) * self._baseline_rms + alpha * rms
            )
            if pitch > 0:
                self._baseline_pitch = (
                    pitch if self._baseline_pitch is None
                    else (1.0 - alpha) * self._baseline_pitch + alpha * pitch
                )
        return estimate

    @staticmethod
    def _estimate(
        frames: list[tuple[float, float]],
        baseline_rms: float | None,
        baseline_pitch: float | None,
    ) -> dict | None:
        if not frames:
            return None
        volumes = np.asarray([rms for rms, _ in frames], dtype=np.float32)
        pitches = np.asarray([pitch for _, pitch in frames if pitch > 0],
                             dtype=np.float32)
        volume_rms = float(np.median(volumes))
        pitch_hz = float(np.median(pitches)) if pitches.size else 0.0
        confidence = min(0.9, 0.35 + 0.06 * min(len(frames), 9))
        if baseline_rms is None:
            arousal = 50.0
        else:
            volume_change = math.log2(max(1.0, volume_rms) / baseline_rms)
            pitch_change = (
                math.log2(pitch_hz / baseline_pitch)
                if pitch_hz > 0 and baseline_pitch
                else 0.0
            )
            volume_variation = float(np.std(volumes) / max(1.0, volume_rms))
            arousal = 50.0 + 24.0 * volume_change + 14.0 * pitch_change
            arousal += min(12.0, volume_variation * 20.0)
        return {
            "arousal": round(max(0.0, min(100.0, arousal))),
            "confidence": confidence,
            "pitch_hz": pitch_hz,
            "volume_rms": volume_rms,
        }
