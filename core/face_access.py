"""Local face enrollment and the optional RYZEN startup access gate.

YuNet detects faces and SFace creates compact face embeddings. Enrolled crops
and embeddings stay under memory/face_access; no face image is sent to a model.
This is a convenience gate, not operating-system authentication or liveness
detection: a sufficiently clear photo may fool a camera-based matcher.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path

import numpy as np

_OWNER = "face_access_startup"
_MATCH_THRESHOLD = 0.40
_ENROLLMENT_DEFAULT = "111915"
_CODE_ROUNDS = 200_000
_CODE_LOCK = threading.Lock()
_CODE_FAILURES = 0
_CODE_PAUSE_UNTIL = 0.0
_PROFILE_CACHE_LOCK = threading.Lock()
_PROFILE_CACHE_STAMP = None
_PROFILE_FEATURE_CACHE: tuple[tuple[str, np.ndarray], ...] = ()
_MATCH_ERROR_LOCK = threading.Lock()
_MATCH_ERROR_LAST = 0.0


def _base_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def _data_dir() -> Path:
    return _base_dir() / "memory" / "face_access"


def _profiles_path() -> Path:
    return _data_dir() / "profiles.json"


def _models():
    import cv2

    face_dir = _base_dir() / "models" / "face"
    detector_path = face_dir / "face_detection_yunet_2023mar.onnx"
    recognizer_path = face_dir / "face_recognition_sface_2021dec_int8.onnx"
    if not detector_path.is_file() or not recognizer_path.is_file():
        raise RuntimeError("The bundled YuNet/SFace face models are missing.")
    detector = cv2.FaceDetectorYN_create(
        str(detector_path), "", (640, 480), 0.65, 0.3, 5000
    )
    recognizer = cv2.FaceRecognizerSF_create(str(recognizer_path), "")
    return cv2, detector, recognizer


def _profiles() -> dict[str, dict]:
    try:
        value = json.loads(_profiles_path().read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _profile_features() -> tuple[tuple[str, np.ndarray], ...]:
    """Read and normalize enrolled vectors once, not once per camera frame."""
    global _PROFILE_CACHE_STAMP, _PROFILE_FEATURE_CACHE
    try:
        stat = _profiles_path().stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = None
    with _PROFILE_CACHE_LOCK:
        if stamp == _PROFILE_CACHE_STAMP:
            return _PROFILE_FEATURE_CACHE
        cached = []
        for item in _profiles().values():
            if not isinstance(item, dict) or not item.get("feature"):
                continue
            try:
                feature = np.asarray(item["feature"], dtype=np.float32).reshape(-1)
                norm = float(np.linalg.norm(feature))
                if norm:
                    feature /= norm
                    cached.append((str(item.get("name") or ""), feature))
            except (KeyError, TypeError, ValueError):
                continue
        _PROFILE_FEATURE_CACHE = tuple(cached)
        _PROFILE_CACHE_STAMP = stamp
        return _PROFILE_FEATURE_CACHE


def list_profiles() -> list[str]:
    return sorted(
        str(item.get("name") or "")
        for item in _profiles().values()
        if isinstance(item, dict) and item.get("feature")
    )


def _write_profiles(data: dict[str, dict]) -> None:
    root = _data_dir()
    root.mkdir(parents=True, exist_ok=True)
    target = _profiles_path()
    temp = target.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, target)


def _enrollment_hash(code: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), salt,
                               _CODE_ROUNDS).hex()


def _verify_enrollment_code(code: str) -> bool:
    global _CODE_FAILURES, _CODE_PAUSE_UNTIL
    with _CODE_LOCK:
        if time.monotonic() < _CODE_PAUSE_UNTIL:
            return False
    from memory.config_manager import load_api_keys, update_config

    saved = load_api_keys().get("face_enrollment_code")
    if not (isinstance(saved, dict) and saved.get("salt") and saved.get("hash")):
        salt = os.urandom(16)
        saved = {"salt": salt.hex(), "hash": _enrollment_hash(_ENROLLMENT_DEFAULT, salt)}
        update_config(face_enrollment_code=saved)
    try:
        actual = _enrollment_hash(str(code or "").strip(), bytes.fromhex(saved["salt"]))
    except (KeyError, ValueError, TypeError):
        return False
    ok = hmac.compare_digest(actual, str(saved.get("hash") or ""))
    with _CODE_LOCK:
        if ok:
            _CODE_FAILURES, _CODE_PAUSE_UNTIL = 0, 0.0
        else:
            _CODE_FAILURES += 1
            if _CODE_FAILURES >= 5:
                _CODE_PAUSE_UNTIL = time.monotonic() + min(300.0, 30.0 * 2 ** (_CODE_FAILURES - 5))
    return ok


def _face_feature(cv2, detector, recognizer, frame):
    height, width = frame.shape[:2]
    size = (width, height)
    # Setting the same detector size on every frame makes OpenCV redo setup
    # work on some builds. Only update it when the camera resolution changes.
    try:
        current_size = tuple(int(v) for v in detector.getInputSize())
    except Exception:
        current_size = None
    if current_size != size:
        detector.setInputSize(size)
    _, faces = detector.detect(frame)
    if faces is None or len(faces) != 1:
        return None, None
    face = faces[0]
    aligned = recognizer.alignCrop(frame, face)
    feature = np.asarray(recognizer.feature(aligned), dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(feature))
    if not norm:
        return None, None
    feature /= norm
    x, y, w, h = (int(round(float(v))) for v in face[:4])
    pad_x, pad_y = int(w * 0.15), int(h * 0.15)
    x0, y0 = max(0, x - pad_x), max(0, y - pad_y)
    x1, y1 = min(width, x + w + pad_x), min(height, y + h + pad_y)
    crop = frame[y0:y1, x0:x1].copy()
    return feature, crop


def _capture_samples(seconds: float = 15.0, wanted: int = 5):
    from core.cameras import Camera, chosen

    cv2, detector, recognizer = _models()
    camera = Camera(chosen(), fast=True, want=(640, 480, 30))
    if not camera.open():
        raise RuntimeError("No working camera is available for face recognition.")
    features, best_crop = [], None
    deadline = time.monotonic() + seconds
    try:
        while time.monotonic() < deadline and len(features) < wanted:
            frame = camera.read()
            if frame is None:
                time.sleep(0.1)
                continue
            feature, crop = _face_feature(cv2, detector, recognizer, frame)
            if feature is not None and crop is not None and crop.size:
                features.append(feature)
                best_crop = crop
            time.sleep(0.18)
    finally:
        camera.release()
    if len(features) < wanted:
        raise RuntimeError(
            "I could not get five clear, single-face frames. Face the camera "
            "with good lighting and try again."
        )
    feature = np.mean(np.stack(features), axis=0)
    feature /= max(float(np.linalg.norm(feature)), 1e-12)
    return cv2, feature, best_crop


def enroll(name: str, code: str) -> str:
    """Enroll a consenting person and keep their face crop and embedding local."""
    person = " ".join(str(name or "").split())[:48]
    if not person:
        return "Give me the person's name so I can label the local face profile."
    try:
        from core import inputlock
        if not inputlock.has_pin():
            return "Set a private UNLOCK PIN in RYZEN settings before enrolling faces."
        if not _verify_enrollment_code(code):
            return "Enrollment code incorrect. No face image was saved."
        cv2, feature, crop = _capture_samples()
        root = _data_dir()
        images = root / "images"
        images.mkdir(parents=True, exist_ok=True)
        profile_id = hashlib.sha256(person.casefold().encode("utf-8")).hexdigest()[:20]
        image_path = images / f"{profile_id}.jpg"
        if not cv2.imwrite(str(image_path), crop, [cv2.IMWRITE_JPEG_QUALITY, 92]):
            raise RuntimeError("The face image could not be saved locally.")
        data = _profiles()
        data[profile_id] = {
            "name": person,
            "feature": feature.astype(float).tolist(),
            "image": str(image_path.relative_to(_base_dir())),
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        _write_profiles(data)
        return f"Face profile saved locally for {person}."
    except Exception as exc:
        return f"Face enrollment failed: {type(exc).__name__}: {exc}"


def match_frame(
    frame, matcher=None, *, include_preview: bool = True,
) -> tuple[str | None, float, bytes | None]:
    """Return the best enrolled name, similarity, and a local JPEG preview."""
    try:
        cv2, detector, recognizer = matcher or _models()
        feature, _ = _face_feature(cv2, detector, recognizer, frame)
        preview = None
        if include_preview:
            ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 58])
            if ok:
                preview = encoded.tobytes()
        if feature is None:
            return None, 0.0, preview
        best_name, best_score = None, 0.0
        for enrolled_name, known in _profile_features():
            if known.shape != feature.shape:
                continue
            score = float(np.dot(feature, known))
            if score > best_score:
                best_name, best_score = enrolled_name, score
        return (best_name if best_score >= _MATCH_THRESHOLD else None,
                best_score, preview)
    except Exception as exc:
        global _MATCH_ERROR_LAST
        now = time.monotonic()
        with _MATCH_ERROR_LOCK:
            should_log = now - _MATCH_ERROR_LAST >= 10.0
            if should_log:
                _MATCH_ERROR_LAST = now
        if should_log:
            print(f"[FaceAccess] recognition frame failed: {type(exc).__name__}: {exc}", flush=True)
        return None, 0.0, None


def start_startup_gate(player=None) -> bool:
    """Hold RYZEN's UI and microphone until an enrolled face is seen."""
    people = list_profiles()
    if not people:
        if player:
            player.write_log("SYS: Face access is not enrolled yet; enroll the owner first.")
        return False
    from core import inputlock
    if not inputlock.has_pin():
        if player:
            player.write_log(
                "ERR: Face access is not active. Set an UNLOCK PIN first so a "
                "camera or recognition failure cannot lock you out."
            )
        return False

    inputlock.hold(
        _OWNER, "RYZEN FACE ACCESS",
        "Checking for an enrolled person. Unknown faces are denied; your unlock PIN is available.",
        fallback=True,
    )
    threading.Thread(target=_scan_until_authorized, daemon=True,
                     name="jarvis-face-gate").start()
    return True


def _scan_until_authorized() -> None:
    from core import inputlock
    from core.cameras import Camera, chosen

    camera = Camera(chosen(), fast=True, want=(640, 480, 30))
    matcher = None
    last_update = 0.0
    previous = None
    streak = 0
    shown_status = None

    def show_status(title: str, line: str, tone: str) -> None:
        nonlocal shown_status
        current = (title, line, tone)
        if current != shown_status:
            inputlock.show(_OWNER, title=title, line=line, tone=tone)
            shown_status = current

    try:
        while inputlock.holds(_OWNER):
            if matcher is None:
                try:
                    matcher = _models()
                except Exception as exc:
                    show_status("ACCESS DENIED",
                                f"Face recognition unavailable: {exc}. Use your unlock PIN.",
                                "bad")
                    time.sleep(2.0)
                    continue
            if not camera.open():
                show_status("ACCESS DENIED", "Camera unavailable. Use your unlock PIN.", "bad")
                time.sleep(2.0)
                continue
            frame = camera.read()
            if frame is None:
                time.sleep(0.15)
                continue
            now = time.monotonic()
            # Face matching runs on each sampled frame, but the UI only needs
            # a fresh preview about ten times per second. Avoid JPEG encoding
            # the camera image on every recognition pass.
            preview_due = now - last_update >= 0.10
            name, score, preview = match_frame(
                frame, matcher, include_preview=preview_due)
            if preview and preview_due:
                inputlock.frame(_OWNER, preview)
                last_update = now
            if name:
                if name == previous:
                    streak += 1
                else:
                    previous, streak = name, 1
                show_status("FACE RECOGNIZED", f"Verifying {name}…", "busy")
                if streak >= 4:
                    show_status("ACCESS GRANTED", f"Welcome, {name}.", "ok")
                    time.sleep(0.35)
                    inputlock.release(_OWNER)
                    print(f"[FaceAccess] recognized {name} (similarity {score:.2f})", flush=True)
                    return
            else:
                previous, streak = None, 0
                show_status("ACCESS DENIED",
                            "No enrolled face recognized. Enter your unlock PIN or look at the camera.",
                            "bad")
            time.sleep(0.08)
    finally:
        camera.release()
