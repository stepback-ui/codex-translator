from __future__ import annotations

import html
import re
from dataclasses import dataclass
from typing import Protocol

import httpx

from .config import Settings


@dataclass(frozen=True, slots=True)
class ProviderResult:
    translated_text: str
    detected_source: str | None = None


class TranslationProvider(Protocol):
    name: str
    configured: bool

    async def translate(self, text: str, source: str, target: str) -> ProviderResult: ...

    async def is_ready(self) -> bool: ...


class TranslationFailure(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class DisabledProvider:
    name = "unconfigured"
    configured = False

    async def is_ready(self) -> bool:
        return False

    async def translate(self, text: str, source: str, target: str) -> ProviderResult:
        raise TranslationFailure(
            "provider_unavailable",
            "翻译服务尚未配置；词典查询仍可正常使用。",
            503,
        )


class LibreTranslateProvider:
    name = "libretranslate"
    configured = True

    def __init__(
        self,
        endpoint: str,
        api_key: str | None,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.endpoint = endpoint.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self.trust_env = not self.endpoint.startswith(
            ("http://127.0.0.1", "http://localhost")
        )

    async def is_ready(self) -> bool:
        try:
            async with httpx.AsyncClient(
                timeout=min(self.timeout_seconds, 2.0),
                transport=self.transport,
                trust_env=self.trust_env,
            ) as client:
                response = await client.get(f"{self.endpoint}/languages")
                response.raise_for_status()
                languages = response.json()
        except (httpx.HTTPError, ValueError):
            return False
        if not isinstance(languages, list):
            return False
        codes = {
            item.get("code")
            for item in languages
            if isinstance(item, dict) and isinstance(item.get("code"), str)
        }
        return "en" in codes and bool({"zh", "zh-Hans"} & codes)

    async def translate(self, text: str, source: str, target: str) -> ProviderResult:
        payload: dict[str, str] = {
            "q": text,
            "source": source,
            "target": target,
            "format": "text",
        }
        if self.api_key:
            payload["api_key"] = self.api_key
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                transport=self.transport,
                trust_env=self.trust_env,
            ) as client:
                response = await client.post(f"{self.endpoint}/translate", json=payload)
                response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise TranslationFailure("provider_timeout", "翻译服务响应超时，请稍后重试。", 504) from exc
        except httpx.HTTPStatusError as exc:
            raise TranslationFailure(
                "provider_error",
                f"翻译服务返回错误（HTTP {exc.response.status_code}）。",
                502,
            ) from exc
        except httpx.HTTPError as exc:
            raise TranslationFailure("provider_unreachable", "无法连接翻译服务。", 502) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise TranslationFailure(
                "invalid_provider_response", "翻译服务返回了无效结果。", 502
            ) from exc
        translated = data.get("translatedText")
        if not isinstance(translated, str) or not translated.strip():
            raise TranslationFailure("invalid_provider_response", "翻译服务返回了无效结果。", 502)
        detected = data.get("detectedLanguage")
        if isinstance(detected, dict):
            detected = detected.get("language")
        return ProviderResult(translated_text=translated.strip(), detected_source=detected)


MYMEMORY_MAX_SEGMENT_BYTES = 500


def _detected_source(text: str) -> str:
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "zh" if cjk >= max(1, latin) else "en"


def _split_utf8_segments(text: str, max_bytes: int = MYMEMORY_MAX_SEGMENT_BYTES) -> list[str]:
    segments: list[str] = []
    remaining = text
    boundaries = set(" \t\r\n.!?。！？；;，,")
    while len(remaining.encode("utf-8")) > max_bytes:
        byte_count = 0
        hard_end = 0
        for index, char in enumerate(remaining):
            char_bytes = len(char.encode("utf-8"))
            if byte_count + char_bytes > max_bytes:
                break
            byte_count += char_bytes
            hard_end = index + 1

        cut = 0
        for index in range(max(1, hard_end // 2), hard_end + 1):
            if remaining[index - 1] in boundaries:
                cut = index
        cut = cut or hard_end
        segments.append(remaining[:cut])
        remaining = remaining[cut:]
    if remaining:
        segments.append(remaining)
    return segments


class MyMemoryProvider:
    name = "mymemory"
    configured = True

    def __init__(
        self,
        endpoint: str,
        email: str | None,
        timeout_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.endpoint = endpoint.rstrip("/")
        self.email = email
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def is_ready(self) -> bool:
        # MyMemory does not expose a lightweight health endpoint. Configuration is
        # considered ready and request failures are still surfaced by translate().
        return True

    async def translate(self, text: str, source: str, target: str) -> ProviderResult:
        detected = _detected_source(text) if source == "auto" else source
        language_codes = {"en": "en", "zh": "zh-CN"}
        params_base = {
            "langpair": f"{language_codes[detected]}|{language_codes[target]}",
            "mt": "1",
        }
        if self.email:
            params_base["de"] = self.email

        translated_segments: list[str] = []
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                for segment in _split_utf8_segments(text):
                    leading = re.match(r"\s*", segment).group(0)
                    trailing = re.search(r"\s*$", segment).group(0)
                    core_end = len(segment) - len(trailing) if trailing else len(segment)
                    core = segment[len(leading):core_end]
                    if not core:
                        translated_segments.append(segment)
                        continue
                    response = await client.get(
                        f"{self.endpoint}/get",
                        params={**params_base, "q": core},
                    )
                    response.raise_for_status()
                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise TranslationFailure(
                            "invalid_provider_response", "翻译服务返回了无效结果。", 502
                        ) from exc
                    response_status = data.get("responseStatus")
                    translated = data.get("responseData", {}).get("translatedText")
                    if response_status != 200 or not isinstance(translated, str) or not translated.strip():
                        message = data.get("responseDetails")
                        if response_status == 429:
                            raise TranslationFailure(
                                "provider_limit", "免费翻译额度已用完，请稍后重试。", 429
                            )
                        raise TranslationFailure(
                            "provider_error",
                            message if isinstance(message, str) and message else "翻译服务返回了错误。",
                            502,
                        )
                    translated_segments.append(
                        f"{leading}{html.unescape(translated.strip())}{trailing}"
                    )
        except TranslationFailure:
            raise
        except httpx.TimeoutException as exc:
            raise TranslationFailure("provider_timeout", "翻译服务响应超时，请稍后重试。", 504) from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429:
                raise TranslationFailure(
                    "provider_limit", "免费翻译额度已用完，请稍后重试。", 429
                ) from exc
            raise TranslationFailure(
                "provider_error",
                f"翻译服务返回错误（HTTP {exc.response.status_code}）。",
                502,
            ) from exc
        except httpx.HTTPError as exc:
            raise TranslationFailure("provider_unreachable", "无法连接翻译服务。", 502) from exc

        return ProviderResult(
            translated_text="".join(translated_segments).strip(),
            detected_source=detected,
        )


def create_provider(settings: Settings) -> TranslationProvider:
    if settings.translation_provider == "mymemory":
        return MyMemoryProvider(
            settings.mymemory_url,
            settings.mymemory_email,
            settings.translation_timeout_seconds,
        )
    if settings.translation_provider not in (None, "libretranslate"):
        return DisabledProvider()
    if not settings.libretranslate_url:
        return DisabledProvider()
    return LibreTranslateProvider(
        settings.libretranslate_url,
        settings.libretranslate_api_key,
        settings.translation_timeout_seconds,
    )
