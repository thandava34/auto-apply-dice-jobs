"""Application outcome categories used by UI, persistence, and reporting."""

from enum import Enum

# Issued only before Dice Submit; allows an explicit retry, not an automatic replay.
DICE_UPLOAD_HOLD = "Needs Review: Dice resume attachment: "


class ApplicationOutcome(str, Enum):
    APPLIED = "applied"
    ALREADY_APPLIED = "already_applied"
    SKIPPED = "skipped"
    BLOCKED = "blocked"
    NEEDS_REVIEW = "needs_review"
    UNCONFIRMED = "unconfirmed"
    FAILED = "failed"


def classify_application_outcome(applied: bool, reason: str | None) -> ApplicationOutcome:
    if applied:
        return ApplicationOutcome.APPLIED
    lowered = (reason or "").strip().lower()
    if "already applied" in lowered:
        return ApplicationOutcome.ALREADY_APPLIED
    if "unconfirmed" in lowered or "no success confirmation" in lowered:
        return ApplicationOutcome.UNCONFIRMED
    if "required application questions" in lowered:
        return ApplicationOutcome.BLOCKED
    if any(token in lowered for token in ("needs review", "pre-submit review")):
        return ApplicationOutcome.NEEDS_REVIEW
    if "resume upload failed" in lowered:
        return ApplicationOutcome.FAILED
    if any(token in lowered for token in (
        "skip", "external apply", "employment", "excluded keyword", "ats no-match",
        "full-time", "full time", "direct-hire", "direct hire",
    )):
        return ApplicationOutcome.SKIPPED
    return ApplicationOutcome.FAILED
