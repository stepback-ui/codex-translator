from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .errors import ApiError
from .models import (
    ErrorBody,
    ErrorResponse,
    HealthResult,
    Suggestion,
    TranslateRequest,
    TranslateResult,
    WordDetail,
)
from .repository import DictionaryRepository, normalize_english_term
from .translator import TranslationFailure, TranslationProvider, create_provider


def detect_language(text: str) -> str:
    cjk = len(re.findall(r"[\u3400-\u9fff]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return "zh" if cjk >= max(1, latin) else "en"


def contains_target_language(text: str, target: str) -> bool:
    pattern = r"[\u3400-\u9fff]" if target == "zh" else r"[A-Za-z]"
    return re.search(pattern, text) is not None


def create_app(
    settings: Settings | None = None,
    provider: TranslationProvider | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    repository = DictionaryRepository(settings.db_path, settings.fixture_path)
    provider = provider or create_provider(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        repository.ensure_ready()
        yield

    app = FastAPI(
        title="Codex 中英翻译器 API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.repository = repository
    app.state.provider = provider
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(ApiError)
    async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
        payload = ErrorResponse(
            error=ErrorBody(code=exc.code, message=exc.message, details=exc.details)
        )
        return JSONResponse(status_code=exc.status_code, content=payload.model_dump(by_alias=True))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "type": item.get("type", "validation_error"),
                "location": list(item.get("loc", ())),
                "message": item.get("msg", "Invalid value"),
            }
            for item in exc.errors()
        ]
        payload = ErrorResponse(
            error=ErrorBody(
                code="validation_error",
                message="请求参数无效。",
                details=details,
            )
        )
        return JSONResponse(status_code=422, content=payload.model_dump(by_alias=True))

    @app.post("/api/v1/translate", response_model=TranslateResult)
    async def translate(payload: TranslateRequest) -> TranslateResult:
        detected = detect_language(payload.text) if payload.source == "auto" else payload.source
        try:
            result = await provider.translate(payload.text, payload.source, payload.target)
        except TranslationFailure as exc:
            raise ApiError(exc.code, exc.message, exc.status_code) from exc
        provider_detected = result.detected_source
        if payload.source == "auto" and provider_detected in ("en", "zh"):
            detected = provider_detected
        translated_text = result.translated_text
        response_provider = provider.name
        if not contains_target_language(translated_text, payload.target):
            dictionary_translation = (
                repository.get_translation(payload.text)
                if detected == "en" and payload.target == "zh"
                else None
            )
            if dictionary_translation:
                translated_text = dictionary_translation
                response_provider = "dictionary"
            else:
                raise ApiError(
                    "translation_unavailable",
                    "翻译服务没有返回目标语言译文；请检查拼写或换一种表达。",
                    502,
                )
        lookup_candidate = payload.text if detected == "en" else translated_text
        dictionary_term = repository.resolve_term(lookup_candidate)
        return TranslateResult(
            translated_text=translated_text,
            detected_source=detected,
            source=payload.source,
            target=payload.target,
            provider=response_provider,
            dictionary_term=dictionary_term,
        )

    @app.get("/api/v1/words/{term}", response_model=WordDetail)
    async def word_detail(term: str) -> WordDetail:
        detail = repository.get_word(term)
        if detail is None:
            raise ApiError("word_not_found", "没有找到该词条。", 404)
        return detail

    @app.get("/api/v1/suggestions", response_model=list[Suggestion])
    async def suggestions(
        q: str = Query(min_length=1, max_length=80),
        lang: str = Query(pattern="^(en|zh)$"),
    ) -> list[Suggestion]:
        return repository.suggestions(q, lang)

    @app.get("/api/v1/health", response_model=HealthResult)
    async def health() -> HealthResult:
        dictionary_ready = repository.is_ready()
        return HealthResult(
            status="ok" if dictionary_ready else "degraded",
            dictionary_ready=dictionary_ready,
            translation_ready=provider.configured,
            provider=provider.name,
        )

    static_dir = settings.static_dir
    if static_dir and static_dir.exists():
        resolved_static_dir = static_dir.resolve()
        assets = static_dir / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str) -> FileResponse:
            requested = (resolved_static_dir / path).resolve()
            if path and requested.is_file() and requested.is_relative_to(resolved_static_dir):
                return FileResponse(requested)
            return FileResponse(resolved_static_dir / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        async def root() -> dict[str, str]:
            return {"name": "Codex 中英翻译器 API", "docs": "/api/docs"}

    return app


app = create_app()
