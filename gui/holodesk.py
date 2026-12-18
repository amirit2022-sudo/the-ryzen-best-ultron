"""Fullscreen camera-backed JARVIS workspace controlled with hand gestures."""
from __future__ import annotations

import threading

import psutil
from PyQt6.QtCore import QLineF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from gui.style import px_font
from gui.theme import C


class HoloDeskOverlay(QWidget):
    frame_ready = pyqtSignal(object, object, str)
    status_changed = pyqtSignal(str)

    _PANELS = ("CLOCK", "SYSTEM", "JARVIS", "WEATHER", "NOTES")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("JARVIS Holo Desk")
        self.setWindowFlags(
            Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setCursor(Qt.CursorShape.BlankCursor)
        self._frame = QImage()
        self._status = "Starting local camera and hand tracking…"
        self._pointer: tuple[float, float] | None = None
        self._stop = threading.Event()
        self._worker = None
        self._positions = {
            "CLOCK": (0.055, 0.14), "SYSTEM": (0.715, 0.13),
            "JARVIS": (0.385, 0.29), "WEATHER": (0.07, 0.59),
            "NOTES": (0.72, 0.58),
        }
        self._hidden: set[str] = set()
        self._panel_rects: dict[str, QRectF] = {}
        self._dock_rects: list[tuple[QRectF, str]] = []
        self._dragging: str | None = None
        self._drag_offset = (0.0, 0.0)
        self._system = (0, 0, 0)
        self.frame_ready.connect(self._apply_frame)
        self.status_changed.connect(self._set_status)
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_system)
        self._refresh_timer.start(2500)
        self._refresh_system()

    def show_fullscreen(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()

    def start(self) -> None:
        self.show_fullscreen()
        self._worker = threading.Thread(
            target=self._run_camera, name="jarvis-holo-desk", daemon=True)
        self._worker.start()

    def _refresh_system(self) -> None:
        try:
            self._system = (
                int(psutil.cpu_percent()),
                int(psutil.virtual_memory().percent),
                int(psutil.disk_usage(psutil.disk_partitions()[0].mountpoint).percent)
                if psutil.disk_partitions() else 0,
            )
        except (OSError, RuntimeError, IndexError, psutil.Error):
            self._system = (0, 0, 0)
        self.update()

    def _apply_frame(self, frame, pointer, action: str) -> None:
        self._frame = frame
        self._pointer = (
            (pointer[0] * self.width(), pointer[1] * self.height())
            if pointer is not None else None
        )
        if self._pointer is not None:
            x, y = self._pointer
            if action == "press":
                dock_action = next(
                    (name for rect, name in self._dock_rects if rect.contains(x, y)), None)
                if dock_action:
                    self._dock_action(dock_action)
                else:
                    panel = next(
                        (name for name, rect in reversed(tuple(self._panel_rects.items()))
                         if QRectF(rect.left(), rect.top(), rect.width(), 36).contains(x, y)),
                        None)
                    if panel:
                        self._dragging = panel
                        origin = self._panel_rects[panel].topLeft()
                        self._drag_offset = (x - origin.x(), y - origin.y())
            elif action == "release":
                self._dragging = None
            elif action == "move" and self._dragging:
                width, height = self._panel_size(self._dragging)
                left = min(max(0.0, x - self._drag_offset[0]),
                           max(0.0, self.width() - width))
                top = min(max(45.0, y - self._drag_offset[1]),
                          max(45.0, self.height() - height - 90))
                self._positions[self._dragging] = (
                    left / max(1, self.width()), top / max(1, self.height()))
        elif action == "release":
            self._dragging = None
        self.update()

    def _set_status(self, text: str) -> None:
        self._status = text
        self.update()

    def _run_camera(self) -> None:
        camera = None
        try:
            import cv2
            from core.cameras import Camera, chosen
            from core.holomat import CursorSmoother, HandTracker, PinchState

            camera = Camera(chosen(), fast=True, want=(960, 540, 30))
            if not camera.open():
                self.status_changed.emit("CAMERA OFFLINE  /  check camera access")
                return

            tracker, gesture, smoother = HandTracker(), PinchState(), CursorSmoother()
            last_status = ""
            while not self._stop.is_set():
                frame = camera.read()
                if frame is None:
                    status = "CAMERA WAITING  /  reconnecting…"
                    if status != last_status:
                        self.status_changed.emit(status)
                        last_status = status
                    self._stop.wait(0.08)
                    continue
                frame = cv2.flip(frame, 1)
                frame = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
                hand = tracker.locate(frame)
                action = gesture.update(hand[2] if hand else None)
                point = None
                if hand:
                    nx, ny = smoother.update(
                        min(0.99, max(0.01, hand[0])),
                        min(0.99, max(0.01, hand[1])))
                    point = (nx, ny)
                    tip = (int(hand[0] * frame.shape[1]), int(hand[1] * frame.shape[0]))
                    cv2.circle(frame, tip, 12, (85, 235, 255), 2, cv2.LINE_AA)
                else:
                    smoother.reset()
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = QImage(
                    rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0],
                    QImage.Format.Format_RGB888).copy()
                self.frame_ready.emit(image, point, action)
                status = (
                    "PINCH A PANEL TITLE TO MOVE  /  OPEN HAND TO RELEASE"
                    if gesture.armed else "SHOW ONE HAND  /  OPEN YOUR HAND TO ARM")
                if status != last_status:
                    self.status_changed.emit(status)
                    last_status = status
        except (ImportError, OSError, RuntimeError) as exc:
            self.status_changed.emit(f"CAMERA UNAVAILABLE  /  {exc}")
        except Exception as exc:
            self.status_changed.emit(
                f"HOLO DESK STOPPED  /  {type(exc).__name__}: {exc}")
            print(f"[Holo Desk] {type(exc).__name__}: {exc}", flush=True)
        finally:
            if camera is not None:
                camera.release()

    def _panel_size(self, name: str) -> tuple[float, float]:
        scale = max(0.75, min(1.0, self.width() / 1366))
        sizes = {
            "CLOCK": (300, 184), "SYSTEM": (340, 184), "JARVIS": (352, 240),
            "WEATHER": (300, 164), "NOTES": (340, 164),
        }
        width, height = sizes[name]
        return width * scale, height * scale

    def _layout_panels(self) -> dict[str, QRectF]:
        result = {}
        for name, (x, y) in self._positions.items():
            if name in self._hidden:
                continue
            width, height = self._panel_size(name)
            left = min(max(0, x * self.width()), max(0, self.width() - width))
            top = min(max(46, y * self.height()), max(46, self.height() - height - 96))
            result[name] = QRectF(left, top, width, height)
        self._panel_rects = result
        return result

    def _dock_action(self, action: str) -> None:
        if action == "CLOSE":
            self.close()
        elif action == "GUIDE":
            self._status = "PINCH A PANEL TITLE TO MOVE  /  SAY WEATHER, NEWS OR NOTE TO JARVIS"
        else:
            if action in self._hidden:
                self._hidden.remove(action)
            else:
                self._hidden.add(action)
        self.update()

    @staticmethod
    def _panel(p: QPainter, rect: QRectF, title: str, code: str = "") -> None:
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        p.fillPath(path, QColor(2, 14, 24, 220))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(C.PRI), 1))
        p.drawPath(path)
        p.setFont(px_font(11, QFont.Weight.DemiBold, mono=True, spacing=0.8))
        p.setPen(QColor(C.PRI))
        p.drawText(QRectF(rect.left() + 16, rect.top() + 8,
                          rect.width() - 70, 24),
                   Qt.AlignmentFlag.AlignVCenter, title)
        p.setFont(px_font(9, mono=True))
        p.setPen(QColor(C.AMB))
        p.drawText(QRectF(rect.right() - 52, rect.top() + 8, 38, 24),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, code)
        p.setPen(QPen(QColor(C.PRI).lighter(130), 1))
        p.drawLine(QLineF(rect.left() + 12, rect.top() + 34,
                          rect.right() - 12, rect.top() + 34))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setClipRect(_event.rect())
        bounds = QRectF(self.rect())
        if not self._frame.isNull():
            p.drawImage(bounds, self._frame)
            p.fillRect(bounds, QColor(0, 8, 17, 102))
        else:
            p.fillRect(bounds, QColor(1, 8, 15))
            p.setPen(QPen(QColor(C.PRI), 1))
            p.drawText(bounds, Qt.AlignmentFlag.AlignCenter,
                       "HOLO DESK  /  WAITING FOR LOCAL CAMERA")
        p.setPen(QPen(QColor(C.PRI).darker(120), 1))
        p.drawText(QRectF(26, 12, self.width() - 52, 26),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "◆  JARVIS HOLO DESK")

        self._layout_panels()
        for name, rect in self._panel_rects.items():
            self._panel(p, rect, name, "LIVE" if name == "SYSTEM" else "JARVIS")
            x, y = rect.left() + 18, rect.top() + 61
            if name == "CLOCK":
                from datetime import datetime
                now = datetime.now()
                p.setPen(QColor(C.TEXT))
                p.setFont(px_font(32, QFont.Weight.DemiBold, mono=True))
                p.drawText(QRectF(x, y, rect.width() - 36, 44),
                           Qt.AlignmentFlag.AlignVCenter, now.strftime("%H:%M:%S"))
                p.setFont(px_font(11))
                p.setPen(QColor(C.TEXT_DIM))
                p.drawText(int(x), int(y + 71), now.strftime("%A, %d %B %Y"))
            elif name == "SYSTEM":
                labels = ("CPU", "RAM", "DISK")
                for i, (label, value) in enumerate(zip(labels, self._system)):
                    gx = x + i * (rect.width() - 44) / 3
                    p.setPen(QPen(QColor(C.PRI).darker(180), 8))
                    p.drawArc(QRectF(gx, y, 56, 56), 0, 360 * 16)
                    p.setPen(QPen(QColor(C.PRI), 8))
                    p.drawArc(QRectF(gx, y, 56, 56), 90 * 16, -int(value * 3.6 * 16))
                    p.setPen(QColor(C.TEXT))
                    p.setFont(px_font(10, QFont.Weight.DemiBold, mono=True))
                    p.drawText(QRectF(gx, y + 16, 56, 24),
                               Qt.AlignmentFlag.AlignCenter, f"{value}%")
                    p.setPen(QColor(C.TEXT_DIM))
                    p.setFont(px_font(8, mono=True))
                    p.drawText(QRectF(gx, y + 60, 56, 18),
                               Qt.AlignmentFlag.AlignCenter, label)
            elif name == "JARVIS":
                p.setPen(QColor(C.PRI))
                p.setFont(px_font(18, QFont.Weight.DemiBold))
                p.drawText(int(x), int(y + 5), "VOICE LINK  /  READY")
                p.setPen(QColor(C.TEXT))
                p.setFont(px_font(11))
                p.drawText(QRectF(x, y + 25, rect.width() - 36, 52),
                           Qt.TextFlag.TextWordWrap,
                           "Speak naturally to ask JARVIS a question or interrupt a response.")
                p.setPen(QColor(C.TEXT_DIM))
                p.setFont(px_font(9, mono=True))
                p.drawText(
                    QRectF(x, y + 80, rect.width() - 36, 34),
                    Qt.TextFlag.TextWordWrap, self._status[:72])
            else:
                prompts = {
                    "WEATHER": ("LIVE WEATHER", "Ask JARVIS aloud for your local forecast."),
                    "NOTES": ("VOICE NOTES", "Say “make a note” and JARVIS will capture it."),
                }
                heading, detail = prompts[name]
                p.setPen(QColor(C.TEXT))
                p.setFont(px_font(15, QFont.Weight.DemiBold))
                p.drawText(int(x), int(y + 4), heading)
                p.setPen(QColor(C.TEXT_DIM))
                p.setFont(px_font(10))
                p.drawText(QRectF(x, y + 16, rect.width() - 36, 50),
                           Qt.TextFlag.TextWordWrap, detail)

        dock_names = ("CLOCK", "SYSTEM", "WEATHER", "JARVIS", "NOTES", "GUIDE", "CLOSE")
        self._dock_rects = []
        spacing = 12
        item_w = min(72, max(48, (self.width() - 40 - spacing * 6) / 7))
        total = item_w * 7 + spacing * 6
        left = (self.width() - total) / 2
        top = self.height() - 82
        for index, name in enumerate(dock_names):
            rect = QRectF(left + index * (item_w + spacing), top, item_w, 58)
            self._dock_rects.append((rect, name))
            active = name not in self._hidden and name not in ("GUIDE", "CLOSE")
            p.setPen(QPen(QColor(C.AMB if name == "CLOSE" else C.PRI), 1))
            p.setBrush(QColor(2, 19, 30, 225) if active else QColor(1, 8, 15, 220))
            p.drawEllipse(rect.adjusted(6, 0, -6, -12))
            p.setPen(QColor(C.TEXT if active else C.TEXT_DIM))
            p.setFont(px_font(8, QFont.Weight.DemiBold, mono=True))
            p.drawText(QRectF(rect.left() - 2, rect.top() + 39, rect.width() + 4, 18),
                       Qt.AlignmentFlag.AlignCenter, name)
        p.setPen(QColor(C.TEXT_DIM))
        p.setFont(px_font(9, mono=True))
        p.drawText(QRectF(20, self.height() - 25, self.width() - 40, 16),
                   Qt.AlignmentFlag.AlignCenter,
                   "ESC / CLOSE TO LEAVE  ·  F11 TOGGLE FULL SCREEN  ·  LOCAL CAMERA ONLY")
        if self._pointer is not None:
            p.setPen(QPen(QColor(C.AMB), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(self._pointer[0] - 8, self._pointer[1] - 8, 16, 16))

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() == Qt.Key.Key_F11:
            if self.isFullScreen():
                self.showNormal()
            else:
                self.show_fullscreen()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        self._stop.set()
        self._refresh_timer.stop()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=0.2)
        super().closeEvent(event)
