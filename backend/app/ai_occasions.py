"""AI birthday entry: turn a pasted list into DRAFT birthdays and anniversaries. Saves nothing.

Same rules as AI trip entry (ai_extract): the prompt lives in backend/prompts/occasions_extract.md,
every value carries the words it came from, and ground() keeps a value only when those words (and
the name itself) are in the user's text. The pasted text is not stored or logged.
"""
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.ai_extract import ExtractError, Val, norm
from app.config import AI_MODEL

PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "occasions_extract.md"


class AIOccasion(BaseModel):
    name: Val
    date: Val = Field(description="MM-DD")
    year: Val | None = None
    kind: Literal["birthday", "anniversary"] = "birthday"
    circle: Literal["family", "friend"] | None = None


class AIOccasions(BaseModel):
    items: list[AIOccasion] = Field(default_factory=list)


def call_model(text: str) -> AIOccasions:
    """One Claude call. Replaced by a fake in tests; never called from tests."""
    import anthropic

    safe = text.replace("</occasion_text>", "</ occasion_text>")
    client = anthropic.Anthropic(timeout=120.0)
    try:
        response = client.beta.messages.parse(
            model=AI_MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=PROMPT_FILE.read_text(encoding="utf-8"),
            messages=[{"role": "user", "content": f"<occasion_text>\n{safe}\n</occasion_text>"}],
            output_format=AIOccasions,
        )
    except anthropic.AuthenticationError:
        raise ExtractError("The AI key isn't valid. Check ANTHROPIC_API_KEY.", 503)
    except anthropic.RateLimitError:
        raise ExtractError("The AI service is busy. Try again in a minute.", 429)
    except (anthropic.APIConnectionError, anthropic.APIStatusError):
        raise ExtractError("The AI service couldn't be reached. Try again.", 502)

    if response.stop_reason == "refusal":
        raise ExtractError("The AI couldn't read this text. Add the dates by hand.", 422)
    if response.stop_reason == "max_tokens":
        raise ExtractError("The list is too long to read in one go. Paste a shorter part.", 422)
    if response.parsed_output is None:
        raise ExtractError("The AI's answer couldn't be read. Try again.", 502)
    return response.parsed_output


def ground(ai: AIOccasions, text: str) -> dict:
    """Keep only entries whose name and date are found in the text; report what was left out."""
    plain = norm(text)
    found = lambda v: v is not None and v.value.strip() and v.evidence.strip() and norm(v.evidence) in plain
    items, dropped = [], []
    for o in ai.items:
        name = o.name.value.strip()[:100]
        if not (found(o.name) and norm(name) in plain):
            dropped.append(f"Name: “{name}”")
            continue
        m = re.fullmatch(r"(\d{1,2})-(\d{1,2})", o.date.value.strip())
        if not (found(o.date) and m and 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(2)) <= 31):
            dropped.append(f"{name}: date “{o.date.value}”")
            continue
        year = None
        if o.year is not None and o.year.value.strip():
            y = o.year.value.strip()
            if found(o.year) and re.fullmatch(r"(19|20)\d\d", y) and y in re.sub(r"\D", " ", text).split():
                year = int(y)
            else:
                dropped.append(f"{name}: year “{y}”")
        items.append({"name": name, "kind": o.kind, "circle": o.circle or "family",
                      "month": int(m.group(1)), "day": int(m.group(2)), "year": year})
    return {"items": items, "dropped": dropped}


def extract(text: str) -> dict:
    return ground(call_model(text), text)
