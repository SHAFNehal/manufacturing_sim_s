"""Normalize raster uploads and map top-left pixel rectangles into plant units."""
from io import BytesIO

from PIL import Image, ImageOps

from .draft import PlantDraft

MAX_BYTES = 12 * 1024 * 1024


def normalize(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Choose a drawing smaller than 12 MiB.")
    try:
        with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as source:
            if source.width * source.height > 24000000:
                raise ValueError("Use a drawing under 24 megapixels.")
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((2048, 2048))
            clean = Image.new("RGB", image.size, "white")
            clean.paste(image, mask=image.getchannel("A"))
            output = BytesIO()
            clean.save(output, format="PNG")
            return output.getvalue(), clean.size
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Upload a readable PNG, JPEG or WebP drawing.") from exc


def _box(raw, width, height):
    if not isinstance(raw, list) or len(raw) != 4 or not all(type(v) in (float, int) for v in raw):
        raise ValueError("Supply [left, top, right, bottom] in pixels.")
    left, top, right, bottom = raw
    if not (0 <= left < right <= width and 0 <= top < bottom <= height):
        raise ValueError("Rectangle lies outside the drawing.")
    return raw


def reconstruct(payload, size):
    if not isinstance(payload, dict) or not isinstance(payload.get("boxes"), dict):
        raise ValueError("Expected draft, floor and boxes.")
    draft = PlantDraft(payload["draft"])
    data = draft.to_dict()
    plant = data.get("plant", {})
    left, top, right, bottom = _box(payload["floor"], *size)
    width, height = right - left, bottom - top
    if not payload["boxes"]:
        raise ValueError("No equipment identified. Supply a clearer drawing or a text description.")
    for cid, box in payload["boxes"].items():
        x, y, x2, y2 = _box(box, *size)
        if cid not in data.get("components", {}) or not (left <= x and top <= y and x2 <= right and y2 <= bottom):
            raise ValueError("Check equipment IDs and floor boundaries.")
    if not (plant.get("width") or plant.get("height")):
        return draft  # Retain the extraction for calibration after the user supplies a dimension.
    sx = plant.get("width", 0) / width
    sy = plant.get("height", 0) / height
    sx, sy = sx or sy, sy or sx
    for key, value in (("width", width * sx), ("height", height * sy)):
        if key not in plant:
            draft.update("plant." + key, value, source="inferred")
    for cid, (x, y, x2, y2) in payload["boxes"].items():
        fields = {"position": [(x - left) * sx, (bottom - y2) * sy],
                  "width": (x2 - x) * sx, "depth": (y2 - y) * sy}
        for field, value in fields.items():
            if field not in data["components"][cid]:
                draft.update(f"components.{cid}.{field}", value, source="inferred")
    return draft
