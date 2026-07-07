"""
Image intelligence powered by Google Gemini Vision.

Performs branding detection, NSFW filtering, relevance scoring,
smart captioning, and OCR text extraction in a single API call.
"""

import asyncio
import json
import re
from dataclasses import dataclass, field

from logger import logger


@dataclass(frozen=True)
class ImageAnalysis:
    """Result of Gemini Vision analysis on an image."""

    has_branding: bool = False
    branding_details: list[str] = field(default_factory=list)
    is_nsfw: bool = False
    relevance_score: int = 5
    visual_caption: str = ""
    extracted_text: str = ""
    recommendation: str = "post_with_image"  # post_with_image | post_text_only | skip


# Sentinel for when analysis is skipped or fails
PASSTHROUGH_ANALYSIS = ImageAnalysis(
    has_branding=False,
    is_nsfw=False,
    relevance_score=7,
    visual_caption="",
    extracted_text="",
    recommendation="post_with_image",
)

VISION_PROMPT = """\
You are an image analyst for an automated news channel bot.

Analyze this image and return a JSON object with exactly these fields:

1. "has_branding" (boolean): Does the image contain visible watermarks, overlay logos, \
channel names, URLs, or promotional text burned into the image? \
Small publisher logos in corners count. Stock photo watermarks count.
2. "branding_details" (list of strings): What specific brands, logos, watermarks, or \
overlay text did you find? Empty list if none.
3. "is_nsfw" (boolean): Does the image contain graphic violence, nudity, \
hate symbols, or other inappropriate content for a public news channel?
4. "relevance_score" (integer 1-10): How relevant is this image to a {category} \
news post about: "{post_text_preview}"? \
10 = perfectly illustrates the news, 1 = completely unrelated stock photo.
5. "visual_caption" (string): One sentence describing what the image shows that \
could enhance the news post. Empty string if the image is generic/unhelpful.
6. "extracted_text" (string): Any important text, numbers, data points, or chart \
labels visible in the image. Empty string if none.

Return ONLY valid JSON. No markdown, no explanation.
"""


class ImageIntel:
    """Google Gemini Vision-powered image analysis."""

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash") -> None:
        self.api_key = api_key
        self.model = model

    async def analyze(
        self,
        image_bytes: bytes,
        post_text: str,
        category: str,
    ) -> ImageAnalysis:
        """Run full image analysis. Returns PASSTHROUGH_ANALYSIS on failure."""
        if not image_bytes:
            return PASSTHROUGH_ANALYSIS

        preview = (post_text or "")[:200].strip()
        prompt = VISION_PROMPT.format(
            category=category or "general",
            post_text_preview=preview,
        )

        try:
            from google import genai
            from google.genai import types as genai_types

            client = genai.Client(api_key=self.api_key)

            image_part = genai_types.Part.from_bytes(
                data=image_bytes,
                mime_type=_guess_mime(image_bytes),
            )

            response = await asyncio.to_thread(
                client.models.generate_content,
                model=self.model,
                contents=[prompt, image_part],
                config=genai_types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=500,
                ),
            )

            raw = (response.text or "").strip()
            parsed = _parse_json_response(raw)
            if parsed is None:
                logger.warning("Gemini Vision returned unparseable response")
                return PASSTHROUGH_ANALYSIS

            has_branding = bool(parsed.get("has_branding", False))
            is_nsfw = bool(parsed.get("is_nsfw", False))
            relevance = _clamp(int(parsed.get("relevance_score", 5)), 1, 10)
            branding_details = parsed.get("branding_details") or []
            visual_caption = str(parsed.get("visual_caption", "")).strip()
            extracted_text = str(parsed.get("extracted_text", "")).strip()

            # Derive recommendation
            if is_nsfw:
                recommendation = "skip"
            elif has_branding:
                recommendation = "post_text_only"
            elif relevance < 4:
                recommendation = "post_text_only"
            else:
                recommendation = "post_with_image"

            analysis = ImageAnalysis(
                has_branding=has_branding,
                branding_details=branding_details if isinstance(branding_details, list) else [],
                is_nsfw=is_nsfw,
                relevance_score=relevance,
                visual_caption=visual_caption,
                extracted_text=extracted_text,
                recommendation=recommendation,
            )

            logger.info(
                "Image analysis: branding=%s nsfw=%s relevance=%d rec=%s",
                has_branding,
                is_nsfw,
                relevance,
                recommendation,
            )
            return analysis

        except Exception:
            logger.exception("Gemini Vision analysis failed")
            return PASSTHROUGH_ANALYSIS


def _guess_mime(data: bytes) -> str:
    """Guess MIME type from magic bytes."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:4] == b"GIF8":
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"  # safe default


def _clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


def _parse_json_response(raw: str) -> dict | None:
    """Extract and parse JSON from Gemini response, handling markdown fences."""
    # Strip markdown code fences if present
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        # Remove opening fence (```json or ```)
        first_newline = cleaned.index("\n") if "\n" in cleaned else len(cleaned)
        cleaned = cleaned[first_newline + 1:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Try to find JSON object in the text
        match = re.search(r"\{[^{}]*\}", raw, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
    return None
