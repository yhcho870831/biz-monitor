from __future__ import annotations

import unittest
from datetime import datetime

from app.services.deadline import is_active_notice
from app.services.post_bid_filter import is_post_bid_notice, post_bid_reason
from app.types import NoticeCandidate

NOW = datetime(2026, 12, 9, 9, 0)


def _candidate(site_code: str, title: str, **overrides) -> NoticeCandidate:
    base = dict(
        site_code=site_code,
        site_notice_key=f"{site_code}-test",
        title=title,
        source_url="https://example.invalid/",
    )
    base.update(overrides)
    return NoticeCandidate(**base)


class PostBidFilterTest(unittest.TestCase):
    def test_post_bid_titles_seen_in_production_are_filtered(self) -> None:
        cases = [
            ("kmiti", "2027년 기상지진장비인증센터 기상분야 검인증장비 유지관리 용역사업 제안서 기술평가표 공지", "기술평가표"),
            ("nia", "충청북도교육청 5단계 스쿨넷서비스 제공사업 제안서 평가결과", "평가결과"),
            ("g2b", "(수의시담) 2027년 보건농림기상 연구관측망 유지관리 용역", "수의시담"),
            ("g2b", "[수의시담] 27년 ADMS 플랫폼 DB CDC 패키지 위탁 유지보수", "수의시담"),
            ("nia", "[입찰공고](취소공고) 한의약 및 고문헌 종합 데이터 개방과제 HW구입", "취소공고"),
            ("g2b", "장기계속 1차 계약체결 요청(e재정배움 운영 및 유지관리)", "계약체결요청"),
            ("nia", "OO사업 우선협상 대상자 선정 결과", "선정결과"),
        ]
        for site_code, title, keyword in cases:
            with self.subTest(title=title):
                candidate = _candidate(site_code, title)
                self.assertEqual(post_bid_reason(candidate), keyword)
                self.assertFalse(is_active_notice(candidate, NOW))

    def test_open_bid_titles_are_kept(self) -> None:
        titles = [
            "2027년 해양기상방송시스템 유지관리 용역사업",
            "「2027년 범정부 데이터분석시스템 운영 및 유지관리 사업」 제안요청서 미공개 자료 열람 안내",
            "(재공고) 2027년 기후예측분야 연구개발 협업 클라우드서버 유지관리 용역",
            "26-공개수의-기상관측장비 유지보수",
            "연구성과 평가 시스템 고도화",
        ]
        for title in titles:
            with self.subTest(title=title):
                self.assertFalse(is_post_bid_notice(_candidate("nia", title)))

    def test_post_bid_notice_is_inactive_even_before_deadline(self) -> None:
        candidate = _candidate(
            "g2b",
            "(수의시담) 2027년 보건농림기상 연구관측망 유지관리 용역",
            deadline_at=datetime(2026, 12, 20, 10, 0),
        )
        self.assertFalse(is_active_notice(candidate, NOW))

    def test_regular_notice_with_future_deadline_stays_active(self) -> None:
        candidate = _candidate(
            "g2b",
            "2027년 해양기상방송시스템 유지관리 용역사업",
            deadline_at=datetime(2026, 12, 22, 10, 0),
        )
        self.assertTrue(is_active_notice(candidate, NOW))


if __name__ == "__main__":
    unittest.main()
