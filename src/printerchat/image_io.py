from __future__ import annotations

import base64
from pathlib import Path
from typing import Optional


def encode_image_as_data_url(path: str) -> str:
    suffix = Path(path).suffix.lower().lstrip(".") or "jpeg"
    if suffix == "jpg":
        suffix = "jpeg"
    with open(path, "rb") as handle:
        data = base64.b64encode(handle.read()).decode("ascii")
    return f"data:image/{suffix};base64,{data}"


def combine_images(top_path: Optional[str], front_path: Optional[str], output_path: str) -> Optional[str]:
    """Combine camera views if Pillow is available; otherwise return the first existing image."""
    candidates = [path for path in [top_path, front_path] if path and Path(path).exists()]
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return candidates[0]

    top = Image.open(candidates[0]).convert("RGB")
    front = Image.open(candidates[1]).convert("RGB")
    target_height = max(top.height, front.height)

    def scale_to_height(image: "Image.Image", height: int) -> "Image.Image":
        if image.height == height:
            return image
        width = int(image.width * (height / image.height))
        return image.resize((width, height))

    top = scale_to_height(top, target_height)
    front = scale_to_height(front, target_height)
    combined = Image.new("RGB", (top.width + front.width, target_height), "black")
    combined.paste(top, (0, 0))
    combined.paste(front, (top.width, 0))
    draw = ImageDraw.Draw(combined)
    draw.text((10, 10), "Top", fill=(255, 255, 255))
    draw.text((top.width + 10, 10), "Front", fill=(255, 255, 255))
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    combined.save(output_path)
    return output_path

