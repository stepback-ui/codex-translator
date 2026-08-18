from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from app.main import contains_target_language, create_app, detect_language
from app.repository import DictionaryRepository
from app.translator import ProviderResult


class RecordingProvider:
    name = "recording"
    configured = True

    def __init__(self, translated_text: str = "你好", detected_source: str = "en"):
        self.translated_text = translated_text
        self.detected_source = detected_source
        self.calls: list[tuple[str, str, str]] = []

    async def translate(self, text: str, source: str, target: str) -> ProviderResult:
        self.calls.append((text, source, target))
        return ProviderResult(self.translated_text, self.detected_source)


def test_detect_language_identifies_chinese() -> None:
    assert detect_language("你好世界，hi") == "zh"


def test_detect_language_handles_english_and_neutral_text() -> None:
    assert detect_language("Hello, 世界") == "en"
    assert detect_language("12345") == "en"


def test_target_language_detection_handles_both_directions() -> None:
    assert contains_target_language("早上好", "zh")
    assert contains_target_language("Good morning", "en")
    assert not contains_target_language("12345", "en")


def test_translate_trims_payload_before_provider(settings) -> None:
    provider = RecordingProvider()
    with TestClient(create_app(settings, provider)) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "  hello  ", "source": "en", "target": "zh"},
        )
    assert response.status_code == 200
    assert provider.calls == [("hello", "en", "zh")]


def test_blank_translation_is_structured_validation_error(settings) -> None:
    with TestClient(create_app(settings, RecordingProvider())) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": " \n\t ", "source": "auto", "target": "zh"},
        )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_explicit_source_is_not_overridden_by_provider_detection(settings) -> None:
    provider = RecordingProvider(detected_source="zh")
    with TestClient(create_app(settings, provider)) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "hello", "source": "en", "target": "zh"},
        )
    assert response.status_code == 200
    assert response.json()["detectedSource"] == "en"


def test_auto_source_uses_provider_detection(settings) -> None:
    provider = RecordingProvider(detected_source="en")
    with TestClient(create_app(settings, provider)) as client:
        response = client.post(
            "/api/v1/translate",
            json={"text": "hello", "source": "auto", "target": "zh"},
        )
    assert response.status_code == 200
    assert response.json()["detectedSource"] == "en"


def test_suggestion_wildcards_are_treated_as_literal_text(settings) -> None:
    with TestClient(create_app(settings, RecordingProvider())) as client:
        percent = client.get("/api/v1/suggestions", params={"q": "%", "lang": "en"})
        underscore = client.get("/api/v1/suggestions", params={"q": "_", "lang": "en"})
    assert percent.json() == []
    assert underscore.json() == []


def test_repository_honors_suggestion_limit(settings) -> None:
    repository = DictionaryRepository(settings.db_path, settings.fixture_path)
    repository.ensure_ready()
    assert len(repository.suggestions("t", "en", limit=1)) == 1


def test_repository_recovers_a_corrupt_existing_database(settings) -> None:
    settings.db_path.write_bytes(b"not a sqlite database")
    repository = DictionaryRepository(settings.db_path, settings.fixture_path)
    repository.ensure_ready()
    assert repository.is_ready()
    assert repository.get_word("hello") is not None


def test_word_lookup_normalizes_case_and_whitespace(settings) -> None:
    repository = DictionaryRepository(settings.db_path, settings.fixture_path)
    repository.ensure_ready()
    detail = repository.get_word("  WENT  ")
    assert detail is not None
    assert detail.word == "go"


def test_parallel_dictionary_reads_remain_consistent(settings) -> None:
    repository = DictionaryRepository(settings.db_path, settings.fixture_path)
    repository.ensure_ready()
    terms = ["hello", "good", "went", "unhappy", "bank"] * 8
    with ThreadPoolExecutor(max_workers=8) as executor:
        words = list(executor.map(repository.resolve_term, terms))
    assert words == ["hello", "good", "go", "unhappy", "bank"] * 8
