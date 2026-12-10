from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import requests

from app.services import ai_relevance

GOOD_ANSWER = json.dumps(
    {
        "fit_score": 82,
        "fit_level": "high",
        "confidence": "medium",
        "recommended_action": "review",
        "reason": "해양기상 유지관리 이력과 가깝습니다.",
        "summary_for_slack": "검토 권고",
        "matched_capabilities": ["해양기상"],
        "risks": [],
    },
    ensure_ascii=False,
)


def _settings(**overrides) -> SimpleNamespace:
    base = dict(
        ai_relevance_gateway_url="https://exaone.example/v1/chat/completions",
        ai_relevance_gateway_token="primary-token",
        ai_relevance_agent="k-exaone_v2.5",
        ai_relevance_timeout_seconds=300,
        ai_relevance_fallback_url="https://nvidia.example/v1/chat/completions",
        ai_relevance_fallback_token="nvidia-token",
        ai_relevance_fallback_models=["nvidia/ultra", "nvidia/super"],
        ai_relevance_fallback_timeout_seconds=90,
        ai_relevance_local_url="http://ollama.example:11434/v1/chat/completions",
        ai_relevance_local_model="qwen3.5:4b",
        ai_relevance_local_timeout_seconds=120,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class _Response:
    def __init__(self, content: str | None, status: int = 200, model: str | None = None):
        self.status_code = status
        self._content = content
        self._model = model

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")

    def json(self) -> dict:
        # OpenAI-compatible shape plus Ollama's native /api/chat shape.
        return {
            "model": self._model,
            "choices": [{"message": {"content": self._content}}],
            "message": {"role": "assistant", "content": self._content},
        }


class FallbackChainTest(unittest.TestCase):
    def _run(self, outcomes, settings=None):
        """outcomes maps model name -> Response or Exception."""
        calls = []
        self.requests_sent = []

        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append((json["model"], (headers or {}).get("Authorization"), timeout))
            self.requests_sent.append((url, json))
            outcome = outcomes[json["model"]]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        with patch.object(ai_relevance.requests, "post", side_effect=fake_post):
            result = ai_relevance._evaluate_with_fallbacks(settings or _settings(), "prompt")
        return result, calls

    def test_primary_success_does_not_call_fallbacks(self) -> None:
        (response, parsed), calls = self._run({"k-exaone_v2.5": _Response(GOOD_ANSWER)})
        self.assertEqual([c[0] for c in calls], ["k-exaone_v2.5"])
        self.assertEqual(response["provider"], "exaone")
        self.assertEqual(parsed["fit_score"], 82)

    def test_primary_timeout_falls_back_to_nvidia(self) -> None:
        (response, parsed), calls = self._run(
            {
                "k-exaone_v2.5": requests.ReadTimeout("Read timed out. (read timeout=310)"),
                "nvidia/ultra": _Response(GOOD_ANSWER, model="nvidia/ultra"),
            }
        )
        self.assertEqual([c[0] for c in calls], ["k-exaone_v2.5", "nvidia/ultra"])
        self.assertEqual(calls[1][1], "Bearer nvidia-token")
        self.assertEqual(calls[1][2], (ai_relevance.CONNECT_TIMEOUT_SECONDS, 90))
        self.assertEqual((response["provider"], response["model"]), ("nvidia", "nvidia/ultra"))
        self.assertEqual(parsed["fit_score"], 82)

    def test_empty_and_unparseable_answers_move_to_next_provider(self) -> None:
        (response, _), calls = self._run(
            {
                "k-exaone_v2.5": _Response(""),
                "nvidia/ultra": _Response("판단할 수 없습니다."),
                "nvidia/super": _Response(GOOD_ANSWER),
            }
        )
        self.assertEqual([c[0] for c in calls], ["k-exaone_v2.5", "nvidia/ultra", "nvidia/super"])
        self.assertEqual(response["model"], "nvidia/super")

    def test_local_model_is_last_and_think_block_is_removed(self) -> None:
        (response, parsed), calls = self._run(
            {
                "k-exaone_v2.5": _Response(None, status=429),
                "nvidia/ultra": requests.ConnectionError("down"),
                "nvidia/super": requests.ReadTimeout("slow"),
                "qwen3.5:4b": _Response("<think>{\"fit_score\": 5}</think>\n" + GOOD_ANSWER),
            }
        )
        self.assertEqual(calls[-1][0], "qwen3.5:4b")
        self.assertIsNone(calls[-1][1])
        self.assertEqual(response["provider"], "ollama")
        self.assertEqual(parsed["fit_score"], 82)

    def test_local_model_uses_native_api_with_large_context_and_json(self) -> None:
        self._run(
            {
                "k-exaone_v2.5": requests.ReadTimeout("slow"),
                "nvidia/ultra": requests.ReadTimeout("slow"),
                "nvidia/super": requests.ReadTimeout("slow"),
                "qwen3.5:4b": _Response(GOOD_ANSWER),
            },
            settings=_settings(ai_relevance_local_num_ctx=16384),
        )
        url, body = self.requests_sent[-1]
        # The OpenAI-compatible path ignores num_ctx and cuts prompts at 4096 tokens.
        self.assertEqual(url, "http://ollama.example:11434/api/chat")
        self.assertEqual(body["options"]["num_ctx"], 16384)
        self.assertEqual(body["format"]["type"], "object")
        self.assertIn("fit_score", body["format"]["required"])
        self.assertEqual(body["options"]["temperature"], 0)
        self.assertIs(body["think"], False)

    def test_key_value_answer_fills_summary_and_lists(self) -> None:
        # A real qwen3.5:4b answer that ignored the JSON schema.
        text = (
            "fit_score: 55\nfit_level: medium\nconfidence: medium\nrecommended_action: watch\n"
            "reason: 레이더 유지관리 관련 과거 사업은 없으나 수치모델 역량이 일부 기여 가능함\n"
            'matched_capabilities: ["수치예보모델 운영기술 개선", "기후예측시스템 검증"]\n'
            'risks: ["레이더 하드웨어 유지관리 역량 없음"]\n'
            "summary_for_slack: 관련 경험은 일부뿐이라 관심만 유지\n\"\n\""
        )
        parsed = ai_relevance._parse_gateway_response({"response": text})
        self.assertEqual(parsed["fit_score"], 55)
        self.assertEqual(parsed["recommended_action"], "watch")
        self.assertEqual(parsed["summary_for_slack"], "관련 경험은 일부뿐이라 관심만 유지")
        self.assertTrue(parsed["reason"].startswith("레이더 유지관리"))
        self.assertEqual(parsed["matched_capabilities"], ["수치예보모델 운영기술 개선", "기후예측시스템 검증"])
        self.assertEqual(parsed["risks"], ["레이더 하드웨어 유지관리 역량 없음"])

    def test_ollama_native_url_accepts_any_configured_form(self) -> None:
        for configured in (
            "http://pc:11434",
            "http://pc:11434/",
            "http://pc:11434/v1",
            "http://pc:11434/v1/chat/completions",
            "http://pc:11434/api/chat",
        ):
            self.assertEqual(ai_relevance._ollama_native_chat_url(configured), "http://pc:11434/api/chat")

    def test_all_failures_raise_with_every_provider_listed(self) -> None:
        with self.assertRaises(RuntimeError) as ctx:
            self._run(
                {
                    "k-exaone_v2.5": requests.ReadTimeout("timed out"),
                    "nvidia/ultra": requests.ReadTimeout("timed out"),
                    "nvidia/super": requests.ReadTimeout("timed out"),
                    "qwen3.5:4b": requests.ConnectionError("refused"),
                }
            )
        message = str(ctx.exception)
        for label in ("primary:k-exaone_v2.5", "nvidia:nvidia/ultra", "nvidia:nvidia/super", "ollama:qwen3.5:4b"):
            self.assertIn(label, message)

    def test_fallbacks_are_skipped_without_credentials(self) -> None:
        settings = _settings(ai_relevance_fallback_token="", ai_relevance_local_url="")
        labels = [label for label, _ in ai_relevance._provider_attempts(settings, "prompt")]
        self.assertEqual(labels, ["primary:k-exaone_v2.5"])


if __name__ == "__main__":
    unittest.main()
