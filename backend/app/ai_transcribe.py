"""AI picture entry, step 1: copy the text out of a picture (ticket, screenshot, photo).

The text goes back into the AI box for the user to check and correct; step 2 is the normal text
reading (ai_extract), whose grounding check keeps only details found in that text. So nothing is
taken from a picture that the user hasn't seen as text first.
The prompt comes from backend/prompts/image_transcribe.md. The picture is not stored or logged.
"""
import base64
import binascii
from pathlib import Path

from app.ai_extract import ExtractError
from app.config import AI_MAX_INPUT_CHARS, AI_MODEL

PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "image_transcribe.md"
MAX_IMAGE_BYTES = 3_750_000          # the API takes up to 5 MB per picture, base64-encoded
NO_TEXT = "[no text found]"

# First bytes of each allowed picture type, so a file can't claim to be something it isn't.
_SIGNATURES = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/gif": (b"GIF87a", b"GIF89a"),
    "image/webp": (b"RIFF",),
}


def check_image(media_type: str, data_b64: str) -> bytes:
    """Decode and check a picture; raises ExtractError (422) with a plain message."""
    try:
        raw = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ExtractError("The picture couldn't be read. Try another file.", 422)
    if not raw:
        raise ExtractError("The picture is empty.", 422)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ExtractError("The picture is too large (over 3.7 MB). Use a smaller one.", 422)
    ok = raw.startswith(_SIGNATURES.get(media_type, ()))
    if media_type == "image/webp":
        ok = ok and raw[8:12] == b"WEBP"
    if not ok:
        raise ExtractError("Only PNG, JPEG, GIF or WebP pictures can be read.", 422)
    return raw


def call_model(media_type: str, data_b64: str) -> str:
    """One Claude call. Replaced by a fake in tests; never called from tests."""
    import anthropic

    client = anthropic.Anthropic(timeout=120.0)
    try:
        response = client.beta.messages.create(
            model=AI_MODEL,
            max_tokens=8000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=PROMPT_FILE.read_text(encoding="utf-8"),
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data_b64}},
                {"type": "text", "text": "Copy the text in this picture."},
            ]}],
        )
    except anthropic.AuthenticationError:
        raise ExtractError("The AI key isn't valid. Check ANTHROPIC_API_KEY.", 503)
    except anthropic.RateLimitError:
        raise ExtractError("The AI service is busy. Try again in a minute.", 429)
    except (anthropic.APIConnectionError, anthropic.APIStatusError):
        raise ExtractError("The AI service couldn't be reached. Try again.", 502)

    if response.stop_reason == "refusal":
        raise ExtractError("The AI couldn't read this picture. Type the details instead.", 422)
    return "".join(b.text for b in response.content if b.type == "text").strip()


def transcribe(media_type: str, data_b64: str) -> str:
    check_image(media_type, data_b64)
    text = call_model(media_type, data_b64).strip()
    if not text or text == NO_TEXT:
        raise ExtractError("No trip details were found in this picture.", 422)
    return text[:AI_MAX_INPUT_CHARS]
