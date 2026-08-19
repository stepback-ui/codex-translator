from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.translator import DisabledProvider, ProviderResult


class StubProvider:
    name = "stub"
    configured = True

    async def translate(self, text: str, source: str, target: str) -> ProviderResult:
        translations = {
            ("hello", "zh"): "你好",
            ("银行", "en"): "bank",
            ("早上好", "en"): "Good morning",
        }
        return ProviderResult(
            translations.get((text, target), f"translated:{text}"),
            "zh" if any("\u3400" <= char <= "\u9fff" for char in text) else "en",
        )


class EchoProvider:
    name = "echo"
    configured = True

    async def translate(self, text: str, source: str, target: str) -> ProviderResult:
        return ProviderResult(text, "zh" if any("\u3400" <= char <= "\u9fff" for char in text) else "en")


def test_health_and_dictionary_detail(settings) -> None:
    with TestClient(create_app(settings, StubProvider())) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json() == {
            "status": "ok",
            "dictionaryReady": True,
            "translationConfigured": True,
            "translationReady": True,
            "provider": "stub",
        }

        response = client.get("/api/v1/words/went")
        assert response.status_code == 200
        body = response.json()
        assert body["word"] == "go"
        assert body["lemma"] == "go"
        assert {form["value"] for form in body["forms"]} >= {"went", "gone", "going"}


def test_sense_scoped_relations_and_reliable_examples(settings) -> None:
    with TestClient(create_app(settings, StubProvider())) as client:
        good = client.get("/api/v1/words/good").json()
        assert len(good["relations"]) == 2
        assert "bad" in good["relations"][0]["antonyms"]
        assert good["examples"][0]["sourceId"] == "project-curated"

        unhappy = client.get("/api/v1/words/unhappy").json()
        assert {root["morpheme"] for root in unhappy["roots"]} == {"un-", "hap", "-y"}


def test_chinese_reverse_suggestions_are_ranked(settings) -> None:
    with TestClient(create_app(settings, StubProvider())) as client:
        response = client.get("/api/v1/suggestions", params={"q": "银行", "lang": "zh"})
        assert response.status_code == 200
        assert response.json()[0]["term"] == "bank"


def test_translation_links_single_word_result(settings) -> None:
    with TestClient(create_app(settings, StubProvider())) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "银行", "source": "auto", "target": "en"},
        )
        assert response.status_code == 200
        assert response.json()["dictionaryTerm"] == "bank"
        assert response.json()["detectedSource"] == "zh"


def test_unchanged_english_result_falls_back_to_dictionary(settings) -> None:
    with TestClient(create_app(settings, EchoProvider())) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "hello", "source": "auto", "target": "zh"},
        )
        assert response.status_code == 200
        assert response.json()["translatedText"] == "int. 你好；喂\nn. 问候"
        assert response.json()["provider"] == "dictionary"
        assert response.json()["dictionaryTerm"] == "hello"


def test_wrong_language_result_without_dictionary_is_an_error(settings) -> None:
    with TestClient(create_app(settings, EchoProvider())) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "notawordzz", "source": "auto", "target": "zh"},
        )
        assert response.status_code == 502
        assert response.json()["error"]["code"] == "translation_unavailable"


def test_unconfigured_provider_keeps_dictionary_available(settings) -> None:
    with TestClient(create_app(settings, DisabledProvider())) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "hello", "source": "en", "target": "zh"},
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "provider_unavailable"
        assert client.get("/api/v1/words/hello").status_code == 200


def test_validation_errors_use_public_error_shape(settings) -> None:
    with TestClient(create_app(settings, StubProvider())) as client:
        same_language = client.post(
            "/api/v1/translate",
            json={"text": "hello", "source": "en", "target": "en"},
        )
        assert same_language.status_code == 422
        assert same_language.json()["error"]["code"] == "validation_error"

        too_long = client.post(
            "/api/v1/translate",
            json={"text": "a" * 5001, "source": "auto", "target": "zh"},
        )
        assert too_long.status_code == 422


def test_missing_word_is_structured_404(settings) -> None:
    with TestClient(create_app(settings, StubProvider())) as client:
        response = client.get("/api/v1/words/definitelynotaword")
        assert response.status_code == 404
        assert response.json() == {
            "error": {
                "code": "word_not_found",
                "message": "没有找到该词条。",
                "details": None,
            }
        }


def test_runtime_clients_are_registered_released_and_protected(settings, monkeypatch) -> None:
    monkeypatch.setenv("RUNTIME_CONTROL_TOKEN", "test-control-token")
    with TestClient(create_app(settings, StubProvider())) as client:
        heartbeat = client.post(
            "/api/v1/runtime/heartbeat",
            json={"clientId": "browser-client_123"},
        )
        assert heartbeat.status_code == 200
        assert heartbeat.json() == {"activeClients": 1, "everConnected": True}

        assert client.get("/api/v1/runtime/activity").status_code == 403
        activity = client.get(
            "/api/v1/runtime/activity",
            headers={"X-Runtime-Token": "test-control-token"},
        )
        assert activity.json() == {"activeClients": 1, "everConnected": True}

        released = client.post(
            "/api/v1/runtime/release",
            json={"clientId": "browser-client_123"},
        )
        assert released.json() == {"activeClients": 0, "everConnected": True}
