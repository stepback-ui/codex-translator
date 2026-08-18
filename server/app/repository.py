from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from .importers import build_fixture_database
from .models import (
    DataSource,
    Example,
    Frequency,
    Meaning,
    RelationGroup,
    Suggestion,
    WordDetail,
    WordForm,
    WordRoot,
)


class DictionaryRepository:
    def __init__(self, db_path: Path, fixture_path: Path):
        self.db_path = db_path
        self.fixture_path = fixture_path

    def ensure_ready(self) -> None:
        if not self.is_ready():
            build_fixture_database(self.fixture_path, self.db_path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def is_ready(self) -> bool:
        try:
            with closing(self._connect()) as connection:
                row = connection.execute("SELECT COUNT(*) AS count FROM words").fetchone()
                return bool(row and row["count"])
        except (OSError, sqlite3.Error):
            return False

    def resolve_term(self, term: str) -> str | None:
        normalized = normalize_english_term(term)
        if not normalized:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT word FROM words WHERE word = ? COLLATE NOCASE", (normalized,)
            ).fetchone()
            if row:
                return str(row["word"])
            row = connection.execute(
                """
                SELECT w.word
                FROM forms f JOIN words w ON w.id = f.word_id
                WHERE f.value = ? COLLATE NOCASE
                ORDER BY CASE WHEN f.label = 'Lemma' THEN 0 ELSE 1 END, w.bnc
                LIMIT 1
                """,
                (normalized,),
            ).fetchone()
            return str(row["word"]) if row else None

    def get_translation(self, term: str) -> str | None:
        resolved = self.resolve_term(term)
        if not resolved:
            return None
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT translation FROM words WHERE word = ? COLLATE NOCASE",
                (resolved,),
            ).fetchone()
            if row is None:
                return None
            translation = str(row["translation"]).strip()
            return translation or None

    def get_word(self, term: str) -> WordDetail | None:
        resolved = self.resolve_term(term)
        if not resolved:
            return None
        with closing(self._connect()) as connection:
            word = connection.execute(
                "SELECT * FROM words WHERE word = ? COLLATE NOCASE", (resolved,)
            ).fetchone()
            if word is None:
                return None
            word_id = int(word["id"])
            meanings = [
                Meaning(
                    part_of_speech=row["part_of_speech"],
                    definition_en=row["definition_en"],
                    definition_zh=row["definition_zh"],
                )
                for row in connection.execute(
                    "SELECT * FROM meanings WHERE word_id = ? ORDER BY id", (word_id,)
                )
            ]
            forms = [
                WordForm(label=row["label"], value=row["value"])
                for row in connection.execute(
                    "SELECT label, value FROM forms WHERE word_id = ? ORDER BY rowid",
                    (word_id,),
                )
            ]
            if term.lower() != resolved.lower():
                forms.insert(0, WordForm(label="查询词", value=term.lower()))
            roots = [
                WordRoot(
                    morpheme=row["morpheme"],
                    root_type=row["root_type"],
                    meaning=row["meaning"],
                    origin=row["origin"],
                )
                for row in connection.execute(
                    "SELECT * FROM roots WHERE word_id = ? ORDER BY rowid", (word_id,)
                )
            ]
            grouped: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(
                lambda: {"synonym": [], "antonym": [], "derived": []}
            )
            for row in connection.execute(
                "SELECT * FROM relations WHERE word_id = ? ORDER BY rowid", (word_id,)
            ):
                grouped[(row["sense"], row["part_of_speech"])][row["relation"]].append(
                    row["target"]
                )
            relations = [
                RelationGroup(
                    sense=sense,
                    part_of_speech=pos,
                    synonyms=values["synonym"],
                    antonyms=values["antonym"],
                    derived=values["derived"],
                )
                for (sense, pos), values in grouped.items()
            ]
            examples = [
                Example(en=row["en"], zh=row["zh"], source_id=row["source_id"])
                for row in connection.execute(
                    "SELECT * FROM examples WHERE word_id = ? ORDER BY rowid LIMIT 3",
                    (word_id,),
                )
            ]
            sources = [
                DataSource(
                    id=row["id"], name=row["name"], url=row["url"], license=row["license"]
                )
                for row in connection.execute(
                    """
                    SELECT DISTINCT s.* FROM sources s
                    JOIN word_sources ws ON ws.source_id = s.id
                    WHERE ws.word_id = ? ORDER BY s.id
                    """,
                    (word_id,),
                )
            ]
            return WordDetail(
                word=word["word"],
                lemma=word["lemma"],
                phonetic=word["phonetic"],
                meanings=meanings,
                forms=forms,
                roots=roots,
                relations=relations,
                examples=examples,
                frequency=Frequency(
                    bnc=word["bnc"],
                    contemporary=word["contemporary"],
                    collins=word["collins"],
                    oxford_3000=bool(word["oxford_3000"]),
                    exam_tags=word["exam_tags"].split() if word["exam_tags"] else [],
                ),
                etymology=word["etymology"],
                sources=sources,
            )

    def suggestions(self, query: str, language: str, limit: int = 8) -> list[Suggestion]:
        query = query.strip().lower()
        if not query:
            return []
        escaped_query = escape_like_pattern(query)
        with closing(self._connect()) as connection:
            if language == "zh":
                rows = connection.execute(
                    """
                    SELECT w.word AS term, w.translation,
                           CASE WHEN z.term = ? THEN 0
                                WHEN z.term LIKE ? ESCAPE '!' THEN 1 ELSE 2 END AS match_rank,
                           MIN(z.rank) AS frequency_rank
                    FROM zh_terms z JOIN words w ON w.id = z.word_id
                    WHERE z.term = ?
                       OR z.term LIKE ? ESCAPE '!'
                       OR z.term LIKE ? ESCAPE '!'
                    GROUP BY w.id
                    ORDER BY match_rank, frequency_rank, length(w.word)
                    LIMIT ?
                    """,
                    (
                        query,
                        f"{escaped_query}%",
                        query,
                        f"{escaped_query}%",
                        f"%{escaped_query}%",
                        limit,
                    ),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT word AS term, translation FROM words
                    WHERE word LIKE ? ESCAPE '!' COLLATE NOCASE
                    ORDER BY CASE WHEN word = ? COLLATE NOCASE THEN 0 ELSE 1 END,
                             COALESCE(bnc, 1000000), length(word)
                    LIMIT ?
                    """,
                    (f"{escaped_query}%", query, limit),
                ).fetchall()
            return [Suggestion(term=row["term"], translation=row["translation"]) for row in rows]


def normalize_english_term(value: str) -> str | None:
    value = value.strip().lower()
    if re.fullmatch(r"[a-z]+(?:[-'][a-z]+)*", value):
        return value
    return None


def escape_like_pattern(value: str) -> str:
    return value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
