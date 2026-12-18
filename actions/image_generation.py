"""Generate images with Gemini/Imagen and save them to the user's Pictures folder."""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any


def _pictures_dir() -> Path:
    base = Path.home() / "Pictures"
    target = base / "JARVIS_Generated"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return (slug[:48] or "image")


def generate_image(parameters: dict, **kwargs: Any) -> str:
    prompt = str((parameters or {}).get("prompt") or "").strip()
    if not prompt:
        return "Please describe the image you want me to generate."

    aspect = str((parameters or {}).get("aspect_ratio") or "1:1").strip()
    if aspect not in {"1:1", "3:4", "4:3", "9:16", "16:9"}:
        aspect = "1:1"

    try:
        count = int((parameters or {}).get("count") or 1)
    except Exception:
        count = 1
    count = max(1, min(4, count))
    negative = str((parameters or {}).get("negative_prompt") or "").strip()

    try:
        from core.gemini import api_key, client
        if not api_key():
            return "Image generation needs a Gemini API key. Add it in Settings."

        from google.genai import types

        cl = client(timeout_ms=120_000)
        config = types.GenerateImagesConfig(
            number_of_images=count,
            aspect_ratio=aspect,
            negative_prompt=negative or None,
            enhance_prompt=True,
            output_mime_type="image/png",
            person_generation="ALLOW_ADULT",
        )

        response = None
        error = ""
        for model in (
            "imagen-4.0-fast-generate-001",
            "imagen-4.0-generate-001",
            "imagen-3.0-generate-002",
        ):
            try:
                response = cl.models.generate_images(
                    model=model,
                    prompt=prompt,
                    config=config,
                )
                if response.generated_images:
                    break
            except Exception as exc:
                error = str(exc)

        if response is None or not response.generated_images:
            return f"I could not generate the image. {error[:180]}".strip()

        target = _pictures_dir()
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        prefix = _slug(prompt)
        saved = []

        for index, generated in enumerate(response.generated_images, start=1):
            image = getattr(generated, "image", None)
            data = getattr(image, "image_bytes", None) if image is not None else None
            if not data:
                continue
            path = target / f"{prefix}-{stamp}-{index}.png"
            path.write_bytes(data)
            saved.append(str(path))

        if not saved:
            return "The image service returned no downloadable image."

        open_first = bool((parameters or {}).get("open"))
        if open_first:
            import os
            os.startfile(saved[0])  # type: ignore[attr-defined]

        label = "\n".join(saved)
        return f"Generated {len(saved)} image(s) and saved them:\n{label}"
    except Exception as exc:
        return f"I could not generate the image: {str(exc)[:240]}"


TOOL = {
    "name": "generate_image",
    "description": (
        "Generate a high-quality image from a text prompt using Imagen and save "
        "the PNG(s) in Pictures/JARVIS_Generated. Use for draw, generate, create, "
        "make, or illustrate an image."
    ),
    "brief": "Generate and save an image from a text prompt.",
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "prompt": {
                "type": "STRING",
                "description": "Detailed image description, including subject, style, lighting, and composition",
            },
            "aspect_ratio": {
                "type": "STRING",
                "enum": ["1:1", "3:4", "4:3", "9:16", "16:9"],
                "description": "Image aspect ratio",
            },
            "negative_prompt": {
                "type": "STRING",
                "description": "Optional things the image should exclude",
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of images to generate, from 1 to 4",
            },
            "open": {
                "type": "BOOLEAN",
                "description": "Open the first generated image immediately",
            },
        },
        "required": ["prompt"],
    },
    "handler": generate_image,
}
