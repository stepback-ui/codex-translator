from __future__ import annotations

import httpx
import pytest

from app.translator import LibreTranslateProvider, MyMemoryProvider, TranslationFailure


@pytest.mark.asyncio
async def test_libretranslate_adapter_maps_payload_and_response() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://translator.example/translate"
        assert b'"api_key":"secret"' in request.content
        return httpx.Response(
            200,
            json={"translatedText": "你好", "detectedLanguage": {"language": "en"}},
        )

    provider = LibreTranslateProvider(
        "https://translator.example/",
        "secret",
        1,
        transport=httpx.MockTransport(handler),
    )
    result = await provider.translate("hello", "auto", "zh")
    assert result.translated_text == "你好"
    assert result.detected_source == "en"


@pytest.mark.asyncio
async def test_libretranslate_readiness_requires_both_languages() -> None:
    async def ready_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/languages"
        return httpx.Response(200, json=[{"code": "en"}, {"code": "zh-Hans"}])

    ready = LibreTranslateProvider(
        "https://translator.example",
        None,
        1,
        transport=httpx.MockTransport(ready_handler),
    )
    assert await ready.is_ready() is True

    missing = LibreTranslateProvider(
        "https://translator.example",
        None,
        1,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json=[{"code": "en"}])
        ),
    )
    assert await missing.is_ready() is False


@pytest.mark.asyncio
async def test_libretranslate_adapter_reports_timeout() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    provider = LibreTranslateProvider(
        "https://translator.example",
        None,
        0.01,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(TranslationFailure) as error:
        await provider.translate("hello", "en", "zh")
    assert error.value.code == "provider_timeout"
    assert error.value.status_code == 504


@pytest.mark.asyncio
async def test_libretranslate_adapter_rejects_invalid_json() -> None:
    provider = LibreTranslateProvider(
        "https://translator.example",
        None,
        1,
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, text="not-json", headers={"content-type": "text/plain"})
        ),
    )
    with pytest.raises(TranslationFailure) as error:
        await provider.translate("hello", "en", "zh")
    assert error.value.code == "invalid_provider_response"


@pytest.mark.asyncio
async def test_mymemory_adapter_maps_languages_and_response() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/get"
        assert request.url.params["q"] == "Hello & welcome"
        assert request.url.params["langpair"] == "en|zh-CN"
        assert request.url.params["mt"] == "1"
        return httpx.Response(
            200,
            json={
                "responseStatus": 200,
                "responseData": {"translatedText": "你好 &amp; 欢迎"},
            },
        )

    provider = MyMemoryProvider(
        "https://api.mymemory.example/",
        None,
        1,
        transport=httpx.MockTransport(handler),
    )
    result = await provider.translate("Hello & welcome", "auto", "zh")
    assert result.translated_text == "你好 & 欢迎"
    assert result.detected_source == "en"


@pytest.mark.asyncio
async def test_mymemory_adapter_splits_requests_at_500_utf8_bytes() -> None:
    requested_segments: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        segment = request.url.params["q"]
        requested_segments.append(segment)
        assert len(segment.encode("utf-8")) <= 500
        assert request.url.params["langpair"] == "zh-CN|en"
        return httpx.Response(
            200,
            json={
                "responseStatus": 200,
                "responseData": {"translatedText": "translated"},
            },
        )

    provider = MyMemoryProvider(
        "https://api.mymemory.example",
        None,
        1,
        transport=httpx.MockTransport(handler),
    )
    result = await provider.translate("今天天气很好。" * 100, "auto", "en")
    assert len(requested_segments) > 1
    assert result.detected_source == "zh"
    assert result.translated_text
