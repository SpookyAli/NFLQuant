"""Seal only fully authored explicit review content; never generate operator decisions."""

from .approval_contract import approval_fingerprint
from .approval_validation import check_review


def seal_approval(plan, authored_manifest):
    """Ordering and hashing only after full semantic validation of supplied content."""
    _, review = check_review(plan, authored_manifest, sealed=False)
    review["approval_fingerprint"] = approval_fingerprint(review)
    return review
