from __future__ import annotations

import unittest

from app.collectors.g2b_links import (
    g2b_bid_detail_url,
    g2b_pre_spec_detail_url,
    is_legacy_g2b_detail_url,
)


class G2bLinksTest(unittest.TestCase):
    def test_bid_link_splits_order_from_notice_number(self) -> None:
        self.assertEqual(
            g2b_bid_detail_url("R26BK01887510-000"),
            "https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01887510&bidPbancOrd=000",
        )
        self.assertEqual(
            g2b_bid_detail_url(" r26bk01893200 - 1 "),
            "https://www.g2b.go.kr/link/PNPE027_01/single/?bidPbancNo=R26BK01893200&bidPbancOrd=001",
        )

    def test_bid_link_defaults_order_to_000(self) -> None:
        self.assertTrue(g2b_bid_detail_url("R26BK01887510").endswith("bidPbancOrd=000"))

    def test_unusable_numbers_give_no_link(self) -> None:
        for value in (None, "", "공고번호 없음", "R26/BK"):
            self.assertIsNone(g2b_bid_detail_url(value))
            self.assertIsNone(g2b_pre_spec_detail_url(value))

    def test_pre_spec_link(self) -> None:
        self.assertEqual(
            g2b_pre_spec_detail_url("R26BD00314188"),
            "https://www.g2b.go.kr/link/PRVA004_02/single/?bfSpecRegNo=R26BD00314188",
        )

    def test_legacy_link_detection(self) -> None:
        self.assertTrue(
            is_legacy_g2b_detail_url(
                "https://www.g2b.go.kr/pn/pnp/pnpe/BidPbac/selectBidPbancDetail.do?bidPbancNo=R26BK1"
            )
        )
        self.assertFalse(is_legacy_g2b_detail_url(g2b_bid_detail_url("R26BK1-000")))
        self.assertFalse(is_legacy_g2b_detail_url(None))


if __name__ == "__main__":
    unittest.main()
