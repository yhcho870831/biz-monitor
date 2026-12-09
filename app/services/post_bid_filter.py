from __future__ import annotations

import re

from app.types import NoticeCandidate


# Titles of notices that a bidder can no longer act on: they come after the
# bid has closed (evaluation sheets, results), cancel the bid, or are only
# open to a designated vendor (수의시담, contract execution requests).
# Matched against the title with all whitespace removed.
POST_BID_TITLE_KEYWORDS = (
    "평가결과",
    "심사결과",
    "선정결과",
    "개찰결과",
    "낙찰결과",
    "협상결과",
    "우선협상대상자",
    "기술평가표",
    "수의시담",
    "취소공고",
    "계약체결요청",
)

_WHITESPACE = re.compile(r"\s+")


def post_bid_reason(candidate: NoticeCandidate) -> str | None:
    """Return the matched keyword when the notice can no longer be bid on."""
    title = _WHITESPACE.sub("", candidate.title or "")
    if not title:
        return None
    for keyword in POST_BID_TITLE_KEYWORDS:
        if keyword in title:
            return keyword
    return None


def is_post_bid_notice(candidate: NoticeCandidate) -> bool:
    return post_bid_reason(candidate) is not None
