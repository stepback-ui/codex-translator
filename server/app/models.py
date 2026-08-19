from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.capitalize() for part in rest)


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
    )


Language = Literal["en", "zh"]
SourceLanguage = Literal["auto", "en", "zh"]


class TranslateRequest(ApiModel):
    text: str = Field(min_length=1, max_length=5000)
    source: SourceLanguage = "auto"
    target: Language

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("text must not be blank")
        return value

    @model_validator(mode="after")
    def languages_must_differ(self) -> "TranslateRequest":
        if self.source != "auto" and self.source == self.target:
            raise ValueError("source and target must differ")
        return self


class TranslateResult(ApiModel):
    translated_text: str
    detected_source: Language
    source: SourceLanguage
    target: Language
    provider: str
    dictionary_term: str | None = None


class Meaning(ApiModel):
    part_of_speech: str
    definition_en: str
    definition_zh: str


class WordForm(ApiModel):
    label: str
    value: str


class WordRoot(ApiModel):
    morpheme: str
    root_type: str
    meaning: str
    origin: str | None = None


class RelationGroup(ApiModel):
    sense: str
    part_of_speech: str
    synonyms: list[str] = Field(default_factory=list)
    antonyms: list[str] = Field(default_factory=list)
    derived: list[str] = Field(default_factory=list)


class Example(ApiModel):
    en: str
    zh: str
    source_id: str


class Frequency(ApiModel):
    bnc: int | None = None
    contemporary: int | None = None
    collins: int | None = None
    oxford_3000: bool = False
    exam_tags: list[str] = Field(default_factory=list)


class DataSource(ApiModel):
    id: str
    name: str
    url: str
    license: str


class WordDetail(ApiModel):
    word: str
    lemma: str
    phonetic: str | None = None
    meanings: list[Meaning] = Field(default_factory=list)
    forms: list[WordForm] = Field(default_factory=list)
    roots: list[WordRoot] = Field(default_factory=list)
    relations: list[RelationGroup] = Field(default_factory=list)
    examples: list[Example] = Field(default_factory=list)
    frequency: Frequency = Field(default_factory=Frequency)
    etymology: str | None = None
    sources: list[DataSource] = Field(default_factory=list)


class Suggestion(ApiModel):
    term: str
    translation: str | None = None


class HealthResult(ApiModel):
    status: Literal["ok", "degraded"]
    dictionary_ready: bool
    translation_configured: bool
    translation_ready: bool
    provider: str


class RuntimeClientRequest(ApiModel):
    client_id: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class RuntimeActivity(ApiModel):
    active_clients: int
    ever_connected: bool


class ErrorBody(ApiModel):
    code: str
    message: str
    details: Any | None = None


class ErrorResponse(ApiModel):
    error: ErrorBody
