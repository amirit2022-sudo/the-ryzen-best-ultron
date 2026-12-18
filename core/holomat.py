"""Local hand tracking for JARVIS's built-in Holo Mat desktop overlay.

The detector and landmark models in models/hands are OpenCV Zoo ONNX models;
their Apache-2.0 notice is in models/hands/NOTICE.md.
"""
from __future__ import annotations

import math
from pathlib import Path
import time


_MODEL_DIR = Path(__file__).resolve().parent.parent / "models" / "hands"


class HandTracker:
    def __init__(self):
        import cv2
        import numpy as np

        self.cv2 = cv2
        self.np = np
        self._palm_interval = 4
        self._frames_since_palm = 0
        self._tracked_palm = None
        self._tracking_points = None
        self.palm = cv2.dnn.readNet(str(_MODEL_DIR / "palm_detection_mediapipe_2023feb.onnx"))
        self.pose = cv2.dnn.readNet(str(_MODEL_DIR / "handpose_estimation_mediapipe_2023feb.onnx"))
        anchors = []
        for stride in (8, 16, 16, 16):
            grid = 192 // stride
            for y in range(grid):
                for x in range(grid):
                    anchors.extend([((x + 0.5) / grid, (y + 0.5) / grid)] * 2)
        if len(anchors) != 2016:
            raise RuntimeError("The bundled palm model has an unexpected anchor layout.")
        self.anchors = np.asarray(anchors, dtype=np.float32)

    def _palms(self, frame):
        cv2, np = self.cv2, self.np
        height, width = frame.shape[:2]
        ratio = min(192 / height, 192 / width)
        resized = cv2.resize(frame, (int(width * ratio), int(height * ratio)))
        pad_w, pad_h = 192 - resized.shape[1], 192 - resized.shape[0]
        left, top = pad_w // 2, pad_h // 2
        padded = cv2.copyMakeBorder(
            resized, top, pad_h - top, left, pad_w - left,
            cv2.BORDER_CONSTANT, value=(0, 0, 0),
        )
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        self.palm.setInput(rgb[np.newaxis, ...])
        box_blob, score_blob = self.palm.forward(self.palm.getUnconnectedOutLayersNames())
        scores = 1 / (1 + np.exp(-score_blob[0, :, 0]))
        deltas = box_blob[0]
        scale = max(width, height)
        centers = (deltas[:, :2] / 192 + self.anchors) * scale
        sizes = deltas[:, 2:4] / 192 * scale
        boxes = np.column_stack((centers - sizes / 2, sizes))
        boxes[:, 0] -= left / ratio
        boxes[:, 1] -= top / ratio
        indices = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), 0.55, 0.3)
        if len(indices) == 0:
            return []
        palms = []
        for index in np.asarray(indices).reshape(-1):
            row = deltas[index]
            center = (row[:2] / 192 + self.anchors[index]) * scale
            size = row[2:4] / 192 * scale
            box = np.array([
                center[0] - size[0] / 2 - left / ratio,
                center[1] - size[1] / 2 - top / ratio,
                center[0] + size[0] / 2 - left / ratio,
                center[1] + size[1] / 2 - top / ratio,
            ])
            points = row[4:18].reshape(7, 2) / 192 + self.anchors[index]
            points = points * scale - np.array([left / ratio, top / ratio])
            palms.append((np.r_[box, points.reshape(-1)], float(scores[index])))
        return palms

    def _crop_pad(self, image, box, rotate=False):
        cv2, np = self.cv2, self.np
        box = np.asarray(box, dtype=np.float32).reshape(2, 2)
        size = box[1] - box[0]
        box += size * np.array([0.0, 0.0] if rotate else [0.0, -0.4])
        center = box.mean(axis=0)
        factor = 4.0 if rotate else 3.0
        half = (box[1] - box[0]) * factor / 2
        box = np.array([center - half, center + half]).astype(np.int32)
        box[:, 0] = np.clip(box[:, 0], 0, image.shape[1])
        box[:, 1] = np.clip(box[:, 1], 0, image.shape[0])
        crop = image[box[0, 1]:box[1, 1], box[0, 0]:box[1, 0]]
        if crop.size == 0:
            return None, None, None
        side = int(np.linalg.norm(crop.shape[:2]) if rotate else max(crop.shape[:2]))
        pad_h, pad_w = side - crop.shape[0], side - crop.shape[1]
        left, top = pad_w // 2, pad_h // 2
        crop = cv2.copyMakeBorder(
            crop, top, pad_h - top, left, pad_w - left,
            cv2.BORDER_CONSTANT, value=(0, 0, 0),
        )
        return crop, box, box[0] - [left, top]

    def _landmarks(self, frame, palm):
        cv2, np = self.cv2, self.np
        box = palm[:4].reshape(2, 2).copy()
        crop, box, bias = self._crop_pad(frame, box, rotate=True)
        if crop is None:
            return None
        box = box - bias
        palm_points = palm[4:18].reshape(7, 2) - bias
        p1, p2 = palm_points[0], palm_points[2]
        angle = math.degrees(math.pi / 2 - math.atan2(-(p2[1] - p1[1]), p2[0] - p1[0]))
        angle = (angle + 180) % 360 - 180
        center = (box[0] + box[1]) / 2
        rotation = cv2.getRotationMatrix2D(tuple(center), angle, 1.0)
        rotated = cv2.warpAffine(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB),
                                 rotation, (crop.shape[1], crop.shape[0]))
        points_h = np.column_stack((palm_points, np.ones(7)))
        rotated_points = np.column_stack((points_h @ rotation[0], points_h @ rotation[1]))
        rotated_box = np.array([rotated_points.min(axis=0), rotated_points.max(axis=0)])
        hand, rotated_box, _ = self._crop_pad(rotated, rotated_box)
        if hand is None:
            return None
        blob = cv2.resize(hand, (224, 224)).astype(np.float32) / 255.0
        self.pose.setInput(blob[np.newaxis, ...])
        landmarks_blob, confidence_blob, _, _ = self.pose.forward(self.pose.getUnconnectedOutLayersNames())
        if float(confidence_blob[0, 0]) < 0.65:
            return None
        landmarks = landmarks_blob[0].reshape(21, 3)
        scale = max((rotated_box[1] - rotated_box[0]) / 224)
        landmarks[:, :2] = (landmarks[:, :2] - 112) * scale
        rotation_zero = cv2.getRotationMatrix2D((0, 0), angle, 1.0)
        rotated_xy = landmarks[:, :2] @ rotation_zero[:, :2]
        inverse = np.linalg.inv(rotation[:, :2])
        rotated_center = rotated_box.mean(axis=0)
        original_center = (rotated_center - rotation[:, 2]) @ inverse.T + bias
        landmarks[:, :2] = rotated_xy + original_center
        return landmarks

    def locate(self, frame):
        """Return mirrored-frame index tip and pinch ratio, or None."""
        np = self.np
        detect_palm = (
            self._tracked_palm is None
            or self._frames_since_palm >= self._palm_interval - 1
        )
        if detect_palm:
            candidates = self._palms(frame)
            if not candidates:
                self._tracked_palm = None
                self._tracking_points = None
                self._frames_since_palm = 0
                return None
            palm, _score = max(candidates, key=lambda item: item[1])
            self._frames_since_palm = 0
        else:
            palm = self._tracked_palm.copy()
            self._frames_since_palm += 1

        landmarks = self._landmarks(frame, palm)
        if landmarks is None:
            self._tracked_palm = None
            self._tracking_points = None
            self._frames_since_palm = 0
            return None

        tracking_points = landmarks[[0, 5, 9, 13, 17], :2]
        if not detect_palm and self._tracking_points is not None:
            shift = np.median(tracking_points - self._tracking_points, axis=0)
            palm.reshape(9, 2)[:] += shift
        self._tracked_palm = palm.copy()
        self._tracking_points = tracking_points.copy()

        wrist, thumb, index, middle_base = landmarks[0], landmarks[4], landmarks[8], landmarks[9]
        hand_size = float(np.linalg.norm(wrist[:2] - middle_base[:2]))
        if hand_size < 1:
            self._tracked_palm = None
            self._tracking_points = None
            self._frames_since_palm = 0
            return None
        pinch_ratio = float(np.linalg.norm(thumb[:2] - index[:2]) / hand_size)
        return float(index[0] / frame.shape[1]), float(index[1] / frame.shape[0]), pinch_ratio


class CursorSmoother:
    """Reduce fingertip jitter while keeping fast hand movements responsive."""

    def __init__(self, min_cutoff: float = 1.2, beta: float = 0.8,
                 derivative_cutoff: float = 1.0):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.derivative_cutoff = derivative_cutoff
        self.reset()

    def reset(self) -> None:
        self._last_time = None
        self._raw = None
        self._filtered = None
        self._derivative = (0.0, 0.0)

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def update(self, x: float, y: float, now: float | None = None) -> tuple[float, float]:
        now = time.monotonic() if now is None else now
        point = (float(x), float(y))
        if self._last_time is None:
            self._last_time = now
            self._raw = point
            self._filtered = point
            return point

        dt = min(0.1, max(0.001, now - self._last_time))
        alpha_d = self._alpha(self.derivative_cutoff, dt)
        filtered = []
        derivatives = []
        for axis in range(2):
            derivative = (point[axis] - self._raw[axis]) / dt
            derivative = self._derivative[axis] + alpha_d * (
                derivative - self._derivative[axis]
            )
            cutoff = self.min_cutoff + self.beta * abs(derivative)
            alpha = self._alpha(cutoff, dt)
            filtered.append(
                self._filtered[axis] + alpha * (point[axis] - self._filtered[axis])
            )
            derivatives.append(derivative)

        self._last_time = now
        self._raw = point
        self._filtered = tuple(filtered)
        self._derivative = tuple(derivatives)
        return self._filtered


class PinchState:
    """Hysteresis for pinch-to-hold mouse input; losing a hand always releases."""

    def __init__(self):
        self.down = False
        self.armed = False

    def update(self, ratio: float | None) -> str:
        if ratio is None:
            self.down = False
            self.armed = False
            return "release"
        if not self.armed:
            if ratio > 0.55:
                self.armed = True
            return "move"
        if not self.down and ratio < 0.32:
            self.down = True
            return "press"
        if self.down and ratio > 0.48:
            self.down = False
            return "release"
        return "move"
