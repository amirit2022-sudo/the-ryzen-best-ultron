"""Fullscreen, input-transparent webcam overlay for hand-driven desktop input."""
from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QLineF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QApplication, QWidget

from gui.style import px_font
from gui.theme import C


class HoloMatOverlay(QWidget):
    frame_ready = pyqtSignal(object, bool)
    status_changed = pyqtSignal(str)
    app_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("RYZEN Holo Mat")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._frame = QImage()
        self._pinching = False
        self._status = "Starting local hand tracking…"
        self._apps = []
        self._apps_lock = threading.Lock()
        self._app_targets = ()
        self._stop = threading.Event()
        self.frame_ready.connect(self._set_frame)
        self.status_changed.connect(self._set_status)
        self._worker = threading.Thread(target=self._run, name="holo-mat", daemon=True)

    def set_apps(self, apps):
        seen = set()
        recent = []
        for app in apps:
            name = str(app).strip()[:80]
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                recent.append(name)
            if len(recent) == 4:
                break
        self._apps = recent
        with self._apps_lock:
            self._app_targets = ()
        self.update()

    def app_at(self, x: float, y: float):
        with self._apps_lock:
            targets = self._app_targets
        for left, top, right, bottom, name in targets:
            if left <= x <= right and top <= y <= bottom:
                return name
        return None

    def show_fullscreen(self):
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()

    def start(self):
        self.show_fullscreen()
        self._worker.start()

    def _set_frame(self, frame, pinching: bool):
        self._frame = frame
        self._pinching = pinching
        self.update()

    def _set_status(self, status: str):
        self._status = status
        self.update()

    def _run(self):
        camera = None
        capture_thread = None
        capture_stop = None
        pyautogui = None
        mouse_down = False
        hidden_cursor_calls = 0
        try:
            import cv2
            import pyautogui as mouse
            from core.cameras import Camera, chosen
            from core.holomat import CursorSmoother, HandTracker, PinchState

            pyautogui = mouse
            pyautogui.FAILSAFE = True
            pyautogui.PAUSE = 0.0
            if os.name == "nt":
                import ctypes
                while hidden_cursor_calls < 20:
                    hidden_cursor_calls += 1
                    if ctypes.windll.user32.ShowCursor(False) < 0:
                        break
            preferred_camera = chosen()
            camera = Camera(preferred_camera, fast=True, want=(640, 480, 30))
            if not camera.open():
                self.status_changed.emit("No working camera found. Say “close Holo Mat”.")
                print(f"[Holo Mat] No working camera found (preferred index: {preferred_camera}).",
                      flush=True)
                return
            print(f"[Holo Mat] Camera {camera.index} opened ({camera.how or 'standard'}).",
                  flush=True)

            tracker = HandTracker()
            gesture = PinchState()
            cursor = CursorSmoother()
            screen_w, screen_h = pyautogui.size()
            latest_frame = [None]
            frame_lock = threading.Lock()
            frame_available = threading.Event()
            capture_stop = threading.Event()
            capture_errors = []

            def read_camera():
                while not capture_stop.is_set():
                    try:
                        captured = camera.read()
                    except Exception as exc:
                        with frame_lock:
                            capture_errors.append(exc)
                            frame_available.set()
                        return
                    if capture_stop.is_set():
                        return
                    with frame_lock:
                        latest_frame[0] = captured
                        frame_available.set()
                    if captured is None and capture_stop.wait(0.08):
                        return

            capture_thread = threading.Thread(
                target=read_camera, name="holo-mat-camera", daemon=True,
            )
            capture_thread.start()
            last_status = 0.0
            camera_missing = False
            while not self._stop.is_set():
                if not frame_available.wait(timeout=0.1):
                    continue
                with frame_lock:
                    frame = latest_frame[0]
                    latest_frame[0] = None
                    capture_error = capture_errors[0] if capture_errors else None
                    frame_available.clear()
                if capture_error is not None:
                    raise RuntimeError(
                        f"Camera capture failed: {type(capture_error).__name__}: {capture_error}"
                    ) from capture_error
                if self._stop.is_set():
                    break
                if frame is None:
                    gesture.update(None)
                    cursor.reset()
                    if mouse_down:
                        self._release_mouse(pyautogui)
                        mouse_down = False
                    if not camera_missing:
                        self.status_changed.emit("Camera lost; waiting for a live picture…")
                        camera_missing = True
                    continue
                camera_missing = False

                frame = cv2.flip(frame, 1)
                frame = cv2.resize(frame, (640, 480), interpolation=cv2.INTER_AREA)
                hand = tracker.locate(frame)
                action = gesture.update(hand[2] if hand else None)
                if hand:
                    nx = min(0.99, max(0.01, hand[0]))
                    ny = min(0.99, max(0.01, hand[1]))
                    smooth_x, smooth_y = cursor.update(nx, ny)
                    target_x = int(smooth_x * max(1, screen_w - 1))
                    target_y = int(smooth_y * max(1, screen_h - 1))
                    pyautogui.moveTo(target_x, target_y)
                    tip = (int(hand[0] * frame.shape[1]), int(hand[1] * frame.shape[0]))
                    ring = (66, 245, 197) if not mouse_down else (255, 190, 66)
                    cv2.circle(frame, tip, 15, ring, 2, cv2.LINE_AA)
                    cv2.circle(frame, tip, 3, ring, -1, cv2.LINE_AA)
                else:
                    cursor.reset()
                if action == "press" and not mouse_down:
                    self._gesture_sound(880)
                    app_name = self.app_at(smooth_x, smooth_y) if hand else None
                    if app_name:
                        self.app_selected.emit(app_name)
                        self.status_changed.emit(f"FOCUSING {app_name}…")
                    else:
                        pyautogui.mouseDown()
                        mouse_down = True
                elif action == "release" and mouse_down:
                    pyautogui.mouseUp()
                    mouse_down = False
                    self._gesture_sound(660)

                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                image = QImage(rgb.data, rgb.shape[1], rgb.shape[0],
                               rgb.strides[0], QImage.Format.Format_RGB888).copy()
                self.frame_ready.emit(image, mouse_down)
                now = time.monotonic()
                if now - last_status > 1.0:
                    if hand is None:
                        status = "LIVE CAMERA  •  Show one hand to control the desktop"
                    elif not gesture.armed:
                        status = "HAND FOUND  •  Open your hand once to enable pinch"
                    elif mouse_down:
                        status = "PINCH HELD  •  Drag across any app; release to drop"
                    else:
                        status = "READY  •  Pinch thumb + index to click or drag any app"
                    self.status_changed.emit(status)
                    last_status = now
        except (ImportError, OSError, RuntimeError) as exc:
            self.status_changed.emit(f"Holo Mat unavailable: {exc}")
        except Exception as exc:
            self.status_changed.emit(f"Holo Mat stopped: {type(exc).__name__}: {exc}")
            print(f"[Holo Mat] {type(exc).__name__}: {exc}")
        finally:
            if capture_stop is not None:
                capture_stop.set()
            if capture_thread is not None:
                capture_thread.join(timeout=0.4)
            if camera is not None:
                camera.release()
            if capture_thread is not None and capture_thread.is_alive():
                capture_thread.join(timeout=0.5)
                if capture_thread.is_alive():
                    print("[Holo Mat] Camera read did not stop after release.", flush=True)
            if mouse_down and pyautogui is not None:
                try:
                    self._release_mouse(pyautogui)
                except Exception as exc:
                    print(f"[Holo Mat] Could not release mouse button: {exc}")
            if hidden_cursor_calls:
                try:
                    import ctypes
                    for _ in range(hidden_cursor_calls):
                        ctypes.windll.user32.ShowCursor(True)
                except Exception as exc:
                    print(f"[Holo Mat] Could not restore the mouse pointer: {exc}", flush=True)

    @staticmethod
    def _gesture_sound(frequency: int) -> None:
        try:
            import winsound
            winsound.Beep(frequency, 32)
        except Exception:
            pass

    @staticmethod
    def _release_mouse(mouse):
        failsafe = mouse.FAILSAFE
        mouse.FAILSAFE = False
        try:
            mouse.mouseUp()
        finally:
            mouse.FAILSAFE = failsafe

    def stop(self):
        self._stop.set()
        if self._worker.is_alive():
            self._worker.join(timeout=0.2)

    @staticmethod
    def _draw_panel(painter, rect: QRectF, accent: QColor):
        panel = QPainterPath()
        panel.addRoundedRect(rect, 10, 10)
        painter.fillPath(panel, QColor(2, 12, 24, 218))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        glow = QColor(accent)
        glow.setAlpha(35)
        painter.setPen(QPen(glow, 7))
        painter.drawPath(panel)
        painter.setPen(QPen(QColor(32, 113, 155, 150), 1))
        painter.drawPath(panel)

        x, y = rect.left(), rect.top()
        right, bottom = rect.right(), rect.bottom()
        size = min(22.0, rect.width() * 0.08)
        painter.setPen(QPen(accent, 2))
        for points in (
            ((x + size, y), (x, y), (x, y + size)),
            ((right - size, y), (right, y), (right, y + size)),
            ((x, bottom - size), (x, bottom), (x + size, bottom)),
            ((right - size, bottom), (right, bottom), (right, bottom - size)),
        ):
            painter.drawLine(QLineF(*points[0], *points[1]))
            painter.drawLine(QLineF(*points[1], *points[2]))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        screen = QRectF(self.rect())
        accent = QColor(C.PRI)
        bright = QColor(C.TEXT)
        muted = QColor(C.TEXT_DIM)
        status = self._status.upper()
        camera_online = (
            not self._frame.isNull()
            and not any(word in status for word in ("CAMERA LOST", "NO WORKING CAMERA",
                                                     "UNAVAILABLE", "STOPPED"))
        )

        if status.startswith("FOCUSING "):
            state, detail, state_color = "FOCUSING APP", status[9:], QColor(C.GREEN)
        elif "PINCH HELD" in status:
            state, detail, state_color = "PINCH HELD", "Dragging — release to drop", QColor(C.AMB)
        elif "READY" in status:
            state, detail, state_color = "READY", "Pinch thumb + index to click or drag", QColor(C.GREEN)
        elif "HAND FOUND" in status:
            state, detail, state_color = "HAND FOUND", "Open your hand once to arm controls", QColor(C.PRI)
        elif camera_online:
            state, detail, state_color = "SEARCHING", "Show one hand to move the pointer", QColor(C.PRI)
        else:
            state, detail, state_color = "CAMERA OFFLINE", "Check the camera, then reopen Holo Mat", QColor(C.AMB)

        # Holo Desk uses the camera as its full-screen canvas, with the HUD
        # panels floating above it. Keep the feed slightly dark so text stays
        # legible while the physical mouse cursor remains outside this layer.
        if not self._frame.isNull():
            painter.drawImage(screen, self._frame)
            painter.fillRect(self.rect(), QColor(0, 7, 14, 105))
        else:
            painter.fillRect(self.rect(), QColor(0, 7, 14, 245))
        grid = QColor(C.PRI)
        grid.setAlpha(24)
        painter.setPen(QPen(grid, 1))
        for x in range(0, self.width(), 80):
            painter.drawLine(x, 0, x, self.height())
        for y in range(0, self.height(), 80):
            painter.drawLine(0, y, self.width(), y)

        # A restrained edge frame makes the transparent layer read as a HUD
        # without tinting or hiding the desktop underneath it.
        edge = QColor(C.PRI)
        edge.setAlpha(35)
        painter.setPen(QPen(edge, 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(screen.adjusted(14, 14, -14, -14), 18, 18)
        tick = QColor(C.PRI)
        tick.setAlpha(135)
        painter.setPen(QPen(tick, 2))
        margin, length = 22, 38
        for x, y, dx, dy in (
            (margin, margin, 1, 1),
            (self.width() - margin, margin, -1, 1),
            (margin, self.height() - margin, 1, -1),
            (self.width() - margin, self.height() - margin, -1, -1),
        ):
            painter.drawLine(x, y, x + dx * length, y)
            painter.drawLine(x, y, x, y + dy * length)

        # Keep RYZEN identifiable in the screen corner while the camera feed
        # and app tiles occupy the center of the fullscreen workspace.
        brand_rect = QRectF(32, 32, 218, 66)
        self._draw_panel(painter, brand_rect, tick)
        painter.setPen(QPen(QColor(C.PRI), 1.4))
        painter.setBrush(QColor(0, 27, 44, 210))
        painter.drawEllipse(QRectF(47, 46, 38, 38))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(53, 52, 26, 26))
        painter.setFont(px_font(15, QFont.Weight.DemiBold, mono=True))
        painter.setPen(bright)
        painter.drawText(QRectF(53, 52, 26, 26),
                         Qt.AlignmentFlag.AlignCenter, "J")
        painter.setFont(px_font(12, QFont.Weight.DemiBold, mono=True, spacing=0.8))
        painter.setPen(bright)
        painter.drawText(96, 59, "RYZEN")
        painter.setFont(px_font(7, mono=True))
        painter.setPen(QColor(C.PRI))
        painter.drawText(97, 78, "DESKTOP ASSISTANT / LIVE")

        # Compact control console with a clear, live state.
        card_x, card_y = 32, max(28, (self.height() - 354) // 2)
        card_w, card_h = min(270, max(210, int(self.width() * 0.19))), 354
        self._draw_panel(painter, QRectF(card_x, card_y, card_w, card_h), tick)
        painter.setFont(px_font(19, QFont.Weight.DemiBold))
        painter.setPen(bright)
        painter.drawText(card_x + 20, card_y + 34, "GESTURE CONTROL")
        painter.setFont(px_font(10, QFont.Weight.DemiBold, mono=True, spacing=1.0))
        painter.setPen(QColor(C.PRI))
        painter.drawText(card_x + 20, card_y + 54, "HOLO MAT  /  DESKTOP INPUT")

        separator = QColor(C.BORDER_B)
        separator.setAlpha(170)
        painter.setPen(QPen(separator, 1))
        painter.drawLine(card_x + 18, card_y + 70, card_x + card_w - 18, card_y + 70)
        painter.setFont(px_font(8, mono=True))
        painter.setPen(muted)
        painter.drawText(card_x + 20, card_y + 96, "GLOBAL DESKTOP CONTROL")
        painter.setFont(px_font(18, QFont.Weight.DemiBold, mono=True))
        painter.setPen(state_color)
        painter.drawText(card_x + 20, card_y + 125, state)
        painter.setFont(px_font(10))
        painter.setPen(bright)
        painter.drawText(
            QRectF(card_x + 20, card_y + 133, card_w - 40, 34),
            Qt.TextFlag.TextWordWrap,
            detail,
        )

        rows = (
            ("01", "POINT", "Index finger moves pointer"),
            ("02", "ARM", "Open hand once"),
            ("03", "PINCH", "Click / drag any app"),
        )
        active_row = 2 if "READY" in status or "PINCH HELD" in status else (
            1 if "HAND FOUND" in status else 0
        )
        row_top = card_y + 172
        for index, (number, title, caption) in enumerate(rows):
            row_y = row_top + index * 51
            active = index == active_row and camera_online
            row_color = QColor(C.PRI if active else C.BORDER)
            row_color.setAlpha(110 if active else 75)
            painter.setPen(QPen(row_color, 1))
            painter.setBrush(QColor(0, 33, 49, 150) if active else QColor(0, 9, 20, 100))
            painter.drawRoundedRect(card_x + 14, row_y, card_w - 28, 43, 6, 6)
            painter.setFont(px_font(10, QFont.Weight.DemiBold, mono=True))
            painter.setPen(state_color if active else muted)
            painter.drawText(card_x + 24, row_y + 18, number)
            painter.setFont(px_font(10, QFont.Weight.DemiBold, mono=True))
            painter.setPen(bright if active else muted)
            painter.drawText(card_x + 52, row_y + 17, title)
            painter.setFont(px_font(8))
            painter.setPen(muted)
            painter.drawText(card_x + 52, row_y + 33, caption)

        # Recent voice-opened apps are quick-focus targets in the HUD.
        route_w, route_h = min(232, max(210, int(self.width() * 0.16))), 286
        route_x, route_y = self.width() - route_w - 32, (self.height() - route_h) // 2
        self._draw_panel(painter, QRectF(route_x, route_y, route_w, route_h), tick)
        painter.setFont(px_font(10, QFont.Weight.DemiBold, mono=True, spacing=0.8))
        painter.setPen(bright)
        painter.drawText(route_x + 18, route_y + 27, "OPEN APPS")
        painter.setPen(QPen(separator, 1))
        painter.drawLine(route_x + 16, route_y + 42, route_x + route_w - 16, route_y + 42)
        painter.setFont(px_font(9, mono=True))
        painter.setPen(muted)
        painter.drawText(route_x + 18, route_y + 65, "PINCH A TILE TO FOCUS")
        painter.setFont(px_font(15, QFont.Weight.DemiBold, mono=True))
        painter.setPen(state_color if camera_online else muted)
        painter.drawText(route_x + 18, route_y + 94,
                         f"{len(self._apps):02d} RECENT")

        tile_width = (route_w - 36) / 2
        tile_height = 66
        tile_gap = 8
        grid_top = route_y + 108
        targets = []
        for index in range(4):
            column, row = index % 2, index // 2
            tile_x = route_x + 14 + column * (tile_width + tile_gap)
            tile_y = grid_top + row * (tile_height + 10)
            tile = QRectF(tile_x, tile_y, tile_width, tile_height)
            name = self._apps[index] if index < len(self._apps) else ""
            active = bool(name)
            tile_color = QColor(C.PRI if active else C.BORDER)
            tile_color.setAlpha(150 if active else 80)
            painter.setPen(QPen(tile_color, 1))
            painter.setBrush(QColor(0, 29, 45, 205) if active else QColor(0, 9, 20, 120))
            painter.drawRoundedRect(tile, 6, 6)
            if active:
                targets.append((
                    tile.left() / max(1, self.width()),
                    tile.top() / max(1, self.height()),
                    tile.right() / max(1, self.width()),
                    tile.bottom() / max(1, self.height()),
                    name,
                ))
                badge = QColor(C.PRI)
                badge.setAlpha(45)
                painter.setPen(QPen(QColor(C.PRI), 1))
                painter.setBrush(badge)
                painter.drawEllipse(QRectF(tile_x + 8, tile_y + 8, 18, 18))
                painter.setFont(px_font(9, QFont.Weight.DemiBold, mono=True))
                painter.setPen(bright)
                painter.drawText(QRectF(tile_x + 8, tile_y + 8, 18, 18),
                                 Qt.AlignmentFlag.AlignCenter, name[:1].upper())
                painter.setFont(px_font(8, QFont.Weight.DemiBold))
                painter.setPen(bright)
                label = painter.fontMetrics().elidedText(
                    name, Qt.TextElideMode.ElideRight, int(tile_width - 14)
                )
                painter.drawText(int(tile_x + 7), int(tile_y + 40), label)
                painter.setFont(px_font(6, mono=True))
                painter.setPen(QColor(C.PRI))
                painter.drawText(int(tile_x + 7), int(tile_y + 55), "PINCH TO FOCUS")
            elif not self._apps and index == 0:
                painter.setFont(px_font(18, QFont.Weight.Light))
                painter.setPen(QColor(C.PRI))
                painter.drawText(tile, Qt.AlignmentFlag.AlignCenter, "+")
                painter.setFont(px_font(7, QFont.Weight.DemiBold, mono=True))
                painter.setPen(muted)
                painter.drawText(int(tile_x + 5), int(tile_y + 56), "SAY: OPEN AN APP")
            else:
                painter.setFont(px_font(13, mono=True))
                painter.setPen(QColor(C.BORDER))
                painter.drawText(tile, Qt.AlignmentFlag.AlignCenter, "—")
        with self._apps_lock:
            self._app_targets = tuple(targets)

        painter.setFont(px_font(7, mono=True))
        painter.setPen(muted)
        painter.drawText(route_x + 18, route_y + route_h - 12,
                         "VOICE-OPENED  /  UP TO 4")

        # Three-step legend anchors the interface without blocking input.
        legend_width = min(780, self.width() - 80)
        legend_x = (self.width() - legend_width) / 2
        legend_y = self.height() - 82
        self._draw_panel(painter, QRectF(legend_x, legend_y, legend_width, 54), tick)
        legend = (
            ("POINT", "INDEX FINGER"),
            ("ARM", "OPEN HAND"),
            ("CLICK / DRAG", "PINCH + RELEASE"),
        )
        column = legend_width / 3
        for index, (heading, hint) in enumerate(legend):
            left = legend_x + index * column
            if index:
                painter.setPen(QPen(separator, 1))
                painter.drawLine(int(left), int(legend_y + 11),
                                 int(left), int(legend_y + 43))
            painter.setFont(px_font(9, QFont.Weight.DemiBold, mono=True))
            painter.setPen(QColor(C.PRI))
            painter.drawText(int(left + 18), int(legend_y + 23), heading)
            painter.setFont(px_font(8, mono=True))
            painter.setPen(muted)
            painter.drawText(int(left + 18), int(legend_y + 39), hint)
        painter.end()

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)
