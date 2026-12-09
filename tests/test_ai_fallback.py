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
        return {"model": self._model, "choices": [{"message": {"content": self._content}}]}


class FallbackChainTest(unittest.TestCase):
    def _run(self, outcomes, settings=None):
        """outcomes maps model name -> Response or Exception."""
        calls = []

        def fake_post(url, headers=None, json=None, timeout=None):
            calls.append((json["model"], headers.get("Authorization"), timeout))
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
