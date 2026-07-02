"""
Image branding — overlays a channel/brand badge on news images.

The badge renders in the bottom-right corner with a semi-transparent
dark background, rounded corners, and clean sans-serif text — matching
the style of professional news watermarks (e.g. "ComSpain").

Usage:
    branded_bytes = await brand_image(raw_bytes, "MyChannel")
"""

import io
import logging
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

# ── Defaults ────────────────────────────────────────────────────────
BADGE_BG = (20, 20, 20, 200)          # near-black, semi-transparent
BADGE_TEXT_COLOR = (255, 255, 255)     # white text
BADGE_FONT_SIZE_RATIO = 0.032         # font size as fraction of image width
BADGE_MIN_FONT = 14
BADGE_MAX_FONT = 42
BADGE_PADDING_H = 0.55                # horizontal padding as fraction of font size
BADGE_PADDING_V = 0.40                # vertical padding
BADGE_MARGIN = 0.020                  # margin from edge as fraction of image width
BADGE_CORNER_RADIUS_RATIO = 0.30      # corner radius as fraction of badge height
MIN_IMAGE_WIDTH = 200                 # skip watermark on tiny images


@lru_cache(maxsize=8)
def _get_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Try to load a clean sans-serif font, fall back to built-in."""
    font_candidates = [
        # Linux / Docker (python:3.11-slim may include DejaVu after apt)
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        # macOS
        "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf",
        # Windows
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
    ]
    for path in font_candidates:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    # Absolute fallback: Pillow built-in bitmap font (not resizable,
    # but better than crashing)
    return ImageFont.load_default()


def _round_rect(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float, float, float],
    radius: float,
    fill: tuple[int, ...],
) -> None:
    """Draw a rounded rectangle (compatible with older Pillow versions)."""
    x0, y0, x1, y1 = xy
    r = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
    # Use Pillow's native rounded_rectangle if available (Pillow ≥ 8.2)
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(xy, radius=r, fill=fill)
    else:
        # Manual fallback: 4 rectangles + 4 corner circles
        draw.rectangle([x0 + r, y0, x1 - r, y1], fill=fill)
        draw.rectangle([x0, y0 + r, x1, y1 - r], fill=fill)
        draw.pieslice([x0, y0, x0 + 2 * r, y0 + 2 * r], 180, 270, fill=fill)
        draw.pieslice([x1 - 2 * r, y0, x1, y0 + 2 * r], 270, 360, fill=fill)
        draw.pieslice([x0, y1 - 2 * r, x0 + 2 * r, y1], 90, 180, fill=fill)
        draw.pieslice([x1 - 2 * r, y1 - 2 * r, x1, y1], 0, 90, fill=fill)


def brand_image_bytes(
    image_bytes: bytes,
    brand_text: str,
    *,
    position: str = "bottom-right",
) -> bytes:
    """Overlay a branded badge on the image and return JPEG bytes.

    Args:
        image_bytes: Raw image bytes (JPEG/PNG/WebP).
        brand_text: The text to render inside the badge (e.g. "@MyCryptoChannel").
        position: Badge placement — "bottom-right" (default), "bottom-left",
                  "top-right", or "top-left".

    Returns:
        JPEG-encoded bytes with the badge composited on.
    """
    if not brand_text or not brand_text.strip():
        return image_bytes

    brand_text = brand_text.strip()

    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    except Exception:
        logger.warning("Could not open image for branding, returning original")
        return image_bytes

    w, h = img.size
    if w < MIN_IMAGE_WIDTH:
        return image_bytes

    # ── Compute sizes ─────────────────────────────────────────────
    font_size = int(max(BADGE_MIN_FONT, min(BADGE_MAX_FONT, w * BADGE_FONT_SIZE_RATIO)))
    font = _get_font(font_size)

    # Measure text
    dummy_draw = ImageDraw.Draw(img)
    bbox = dummy_draw.textbbox((0, 0), brand_text, font=font)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    pad_h = int(font_size * BADGE_PADDING_H)
    pad_v = int(font_size * BADGE_PADDING_V)
    badge_w = text_w + pad_h * 2
    badge_h = text_h + pad_v * 2
    margin = int(max(8, w * BADGE_MARGIN))
    corner_r = int(badge_h * BADGE_CORNER_RADIUS_RATIO)

    # ── Position ──────────────────────────────────────────────────
    if position == "bottom-right":
        bx = w - badge_w - margin
        by = h - badge_h - margin
    elif position == "bottom-left":
        bx = margin
        by = h - badge_h - margin
    elif position == "top-right":
        bx = w - badge_w - margin
        by = margin
    elif position == "top-left":
        bx = margin
        by = margin
    else:
        bx = w - badge_w - margin
        by = h - badge_h - margin

    # ── Draw badge on a transparent overlay ───────────────────────
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    _round_rect(draw, (bx, by, bx + badge_w, by + badge_h), corner_r, fill=BADGE_BG)

    # Center text inside the badge
    tx = bx + (badge_w - text_w) // 2 - bbox[0]
    ty = by + (badge_h - text_h) // 2 - bbox[1]
    draw.text((tx, ty), brand_text, font=font, fill=BADGE_TEXT_COLOR)

    # Composite
    img = Image.alpha_composite(img, overlay)

    # ── Export as JPEG ────────────────────────────────────────────
    out = img.convert("RGB")
    buf = io.BytesIO()
    buf.name = "branded.jpg"
    out.save(buf, format="JPEG", quality=92)
    buf.seek(0)
    return buf.getvalue()
