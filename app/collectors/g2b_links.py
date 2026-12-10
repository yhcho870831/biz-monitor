"""Stable links to single G2B (나라장터) notices.

The 차세대 나라장터 screens are WebSquare menus, so the old
``selectBidPbancDetail.do?bidPbancNo=...`` address answers "페이지를 찾을수 없습니다".
The ``/link/<screen id>/single/`` addresses open one screen directly and take
the notice key as query parameters. Both were checked in a browser on
2026-12-10, for 일반용역 and 공사 notices and for 사전규격.
"""

from __future__ import annotations

import re
from urllib.parse import urlencode

# 입찰공고상세조회(통합): opens 입찰공고상세[일반용역], [공사], ... by notice number.
G2B_BID_DETAIL_LINK = "https://www.g2b.go.kr/link/PNPE027_01/single/"
# 사전규격상세조회, keyed on 사전규격등록번호 (bfSpecRegNo).
G2B_PRE_SPEC_DETAIL_LINK = "https://www.g2b.go.kr/link/PRVA004_02/single/"
DEFAULT_BID_ORDER = "000"

# "R26BK01887510-000" or "R26BK01887510" (order defaults to 000).
_BID_NOTICE_NO = re.compile(r"^\s*([A-Z0-9]+?)\s*(?:-\s*(\d{1,3}))?\s*$", re.IGNORECASE)
_LEGACY_DETAIL_MARKER = "selectBidPbancDetail.do"


def g2b_bid_detail_url(notice_no: str | None) -> str | None:
    """Link to one 입찰공고 from its notice number, such as R26BK01887510-000."""
    match = _BID_NOTICE_NO.match(notice_no or "")
    if not match:
        return None
    number, order = match.group(1).upper(), match.group(2) or DEFAULT_BID_ORDER
    return G2B_BID_DETAIL_LINK + "?" + urlencode(
        {"bidPbancNo": number, "bidPbancOrd": order.zfill(3)}
    )


def g2b_pre_spec_detail_url(spec_reg_no: str | None) -> str | None:
    """Link to one 사전규격 from its 사전규격등록번호, such as R26BD00314188."""
    value = (spec_reg_no or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]+", value):
        return None
    return G2B_PRE_SPEC_DETAIL_LINK + "?" + urlencode({"bfSpecRegNo": value.upper()})


def is_legacy_g2b_detail_url(url: str | None) -> bool:
    return _LEGACY_DETAIL_MARKER in (url or "")
