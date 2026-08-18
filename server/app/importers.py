from __future__ import annotations

import csv
import json
import re
import sqlite3
import zipfile
from collections import defaultdict
from itertools import zip_longest
from pathlib import Path
from typing import Any, Iterable

from .schema import SCHEMA


EXCHANGE_LABELS = {
    "p": "过去式",
    "d": "过去分词",
    "i": "现在分词",
    "3": "第三人称单数",
    "r": "比较级",
    "t": "最高级",
    "s": "复数",
    "0": "Lemma",
    "1": "词形类型",
}

DEFAULT_SOURCES = [
    {
        "id": "ecdict",
        "name": "ECDICT",
        "url": "https://github.com/skywind3000/ECDICT",
        "license": "MIT",
    },
    {
        "id": "oewn",
        "name": "Open English WordNet",
        "url": "https://github.com/globalwordnet/english-wordnet",
        "license": "CC BY 4.0 and WordNet License",
    },
    {
        "id": "openetymology",
        "name": "OpenEtymology public wordbooks",
        "url": "https://github.com/openetymology/OpenEtymology",
        "license": "CC BY-SA 4.0",
    },
    {
        "id": "project-curated",
        "name": "Codex Translator curated fixture",
        "url": "https://github.com/",
        "license": "CC0-1.0",
    },
]


def connect_database(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA)
    return connection


def _reset_database(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    for suffix in ("-shm", "-wal"):
        sidecar = Path(f"{db_path}{suffix}")
        if sidecar.exists():
            sidecar.unlink()


def _insert_source(connection: sqlite3.Connection, source: dict[str, str]) -> None:
    connection.execute(
        "INSERT OR REPLACE INTO sources(id, name, url, license) VALUES(?, ?, ?, ?)",
        (source["id"], source["name"], source["url"], source["license"]),
    )


def _insert_word(connection: sqlite3.Connection, entry: dict[str, Any]) -> int:
    frequency = entry.get("frequency", {})
    cursor = connection.execute(
        """
        INSERT INTO words(
            word, lemma, phonetic, translation, bnc, contemporary, collins,
            oxford_3000, exam_tags, etymology
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            entry["word"].strip().lower(),
            entry.get("lemma", entry["word"]).strip().lower(),
            entry.get("phonetic"),
            entry.get("translation", ""),
            frequency.get("bnc"),
            frequency.get("contemporary"),
            frequency.get("collins"),
            int(bool(frequency.get("oxford3000", False))),
            " ".join(frequency.get("examTags", [])),
            entry.get("etymology"),
        ),
    )
    word_id = int(cursor.lastrowid)

    connection.execute(
        "INSERT INTO words_fts(rowid, word, translation) VALUES(?, ?, ?)",
        (word_id, entry["word"].lower(), entry.get("translation", "")),
    )

    for meaning in entry.get("meanings", []):
        connection.execute(
            """
            INSERT INTO meanings(word_id, part_of_speech, definition_en, definition_zh)
            VALUES(?, ?, ?, ?)
            """,
            (
                word_id,
                meaning.get("partOfSpeech", ""),
                meaning.get("definitionEn", ""),
                meaning.get("definitionZh", ""),
            ),
        )

    for form in entry.get("forms", []):
        connection.execute(
            "INSERT OR IGNORE INTO forms(word_id, label, value) VALUES(?, ?, ?)",
            (word_id, form["label"], form["value"].lower()),
        )

    for root in entry.get("roots", []):
        connection.execute(
            """
            INSERT OR IGNORE INTO roots(word_id, morpheme, root_type, meaning, origin)
            VALUES(?, ?, ?, ?, ?)
            """,
            (
                word_id,
                root["morpheme"],
                root.get("rootType", "root"),
                root.get("meaning", ""),
                root.get("origin"),
            ),
        )

    for group in entry.get("relations", []):
        for relation, key in (
            ("synonym", "synonyms"),
            ("antonym", "antonyms"),
            ("derived", "derived"),
        ):
            for target in group.get(key, []):
                connection.execute(
                    """
                    INSERT OR IGNORE INTO relations(
                        word_id, sense, part_of_speech, relation, target
                    ) VALUES(?, ?, ?, ?, ?)
                    """,
                    (
                        word_id,
                        group.get("sense", ""),
                        group.get("partOfSpeech", ""),
                        relation,
                        target.lower(),
                    ),
                )

    for example in entry.get("examples", [])[:3]:
        connection.execute(
            """
            INSERT OR IGNORE INTO examples(word_id, en, zh, source_id)
            VALUES(?, ?, ?, ?)
            """,
            (
                word_id,
                example["en"],
                example["zh"],
                example.get("sourceId", "project-curated"),
            ),
        )

    source_ids = set(entry.get("sourceIds", []))
    source_ids.update(example.get("sourceId", "project-curated") for example in entry.get("examples", []))
    for source_id in source_ids:
        connection.execute(
            "INSERT OR IGNORE INTO word_sources(word_id, source_id) VALUES(?, ?)",
            (word_id, source_id),
        )

    for term in set(entry.get("zhTerms", [])) | set(
        extract_zh_terms(entry.get("translation", ""))
    ):
        connection.execute(
            "INSERT OR IGNORE INTO zh_terms(term, word_id, rank) VALUES(?, ?, ?)",
            (term, word_id, frequency.get("bnc") or 1_000_000),
        )
    return word_id


def build_fixture_database(fixture_path: Path, db_path: Path, *, force: bool = True) -> None:
    if force:
        _reset_database(db_path)
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    connection = connect_database(db_path)
    try:
        for source in fixture.get("sources", DEFAULT_SOURCES):
            _insert_source(connection, source)
        for entry in fixture["words"]:
            _insert_word(connection, entry)
        connection.commit()
    finally:
        connection.close()


def parse_exchange(value: str) -> tuple[str | None, list[dict[str, str]]]:
    lemma: str | None = None
    forms: list[dict[str, str]] = []
    for item in filter(None, value.split("/")):
        code, separator, word = item.partition(":")
        if not separator or not word:
            continue
        if code == "0":
            lemma = word.lower()
        forms.append({"label": EXCHANGE_LABELS.get(code, code), "value": word.lower()})
    return lemma, forms


def extract_zh_terms(value: str) -> list[str]:
    terms: list[str] = []
    for chunk in re.findall(r"[\u3400-\u9fff]{1,12}", value):
        if chunk not in terms:
            terms.append(chunk)
    return terms[:24]


def _split_meanings(definition: str, translation: str, pos: str) -> list[dict[str, str]]:
    definitions = [line.strip() for line in definition.splitlines() if line.strip()]
    translations = [line.strip() for line in translation.splitlines() if line.strip()]
    positions = [item.split(":", 1)[0] for item in pos.split("/") if item]
    default_pos = positions[0] if positions else ""
    return [
        {
            "partOfSpeech": default_pos,
            "definitionEn": en or "",
            "definitionZh": zh or "",
        }
        for en, zh in zip_longest(definitions, translations, fillvalue="")
    ]


def import_ecdict(
    csv_path: Path,
    db_path: Path,
    *,
    wordroot_path: Path | None = None,
    force: bool = True,
) -> int:
    if force:
        _reset_database(db_path)
    connection = connect_database(db_path)
    roots_by_word: dict[str, list[dict[str, str]]] = defaultdict(list)
    if wordroot_path and wordroot_path.exists():
        payload = json.loads(wordroot_path.read_text(encoding="utf-8"))
        for value in payload.values():
            root = {
                "morpheme": value.get("root", ""),
                "rootType": value.get("class", "root"),
                "meaning": value.get("meaning", ""),
                "origin": value.get("origin"),
            }
            for example in value.get("example", []):
                normalized = re.sub(r"\d+$", "", example.strip().lower())
                if normalized and " " not in normalized:
                    roots_by_word[normalized].append(root)

    try:
        for source in DEFAULT_SOURCES:
            _insert_source(connection, source)
        count = 0
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                word = (row.get("word") or "").strip().lower()
                if not word:
                    continue
                lemma, forms = parse_exchange(row.get("exchange", ""))
                tags = (row.get("tag") or "").split()
                try:
                    entry = {
                        "word": word,
                        "lemma": lemma or word,
                        "phonetic": row.get("phonetic") or None,
                        "translation": row.get("translation") or "",
                        "meanings": _split_meanings(
                            row.get("definition") or "",
                            row.get("translation") or "",
                            row.get("pos") or "",
                        ),
                        "forms": forms,
                        "roots": roots_by_word.get(word, []),
                        "frequency": {
                            "bnc": _optional_int(row.get("bnc")),
                            "contemporary": _optional_int(row.get("frq")),
                            "collins": _optional_int(row.get("collins")),
                            "oxford3000": bool(_optional_int(row.get("oxford"))),
                            "examTags": tags,
                        },
                        "sourceIds": ["ecdict"],
                    }
                    _insert_word(connection, entry)
                except sqlite3.IntegrityError:
                    continue
                count += 1
                if count % 5000 == 0:
                    connection.commit()
        connection.commit()
        return count
    finally:
        connection.close()


def _optional_int(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except ValueError:
        return None


def parse_openetymology_html(html: str) -> list[dict[str, Any]]:
    """Parse labelled OpenEtymology EPUB entries.

    The public books are presentation-oriented, so the parser accepts both
    article/entry containers and heading-delimited chapters. Unrecognised
    layouts are skipped instead of manufacturing lexical content.
    """
    try:
        from bs4 import BeautifulSoup
    except ImportError as exc:  # pragma: no cover - optional full-data path
        raise RuntimeError("beautifulsoup4 is required for EPUB imports") from exc

    soup = BeautifulSoup(html, "html.parser")
    containers = list(soup.select("article, .entry, .word-entry"))
    if not containers:
        containers = [node.parent for node in soup.select("h1, h2") if node.parent]

    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for container in containers:
        heading = container.select_one("h1, h2, h3, [data-word]")
        if heading is None:
            continue
        word = (heading.get("data-word") or heading.get_text(" ", strip=True)).lower()
        word = re.sub(r"[^a-z'-]", "", word)
        if not word or word in seen:
            continue
        text = container.get_text("\n", strip=True)
        example_pairs: list[dict[str, str]] = []
        english_lines = re.findall(r"(?:例句|Example)\s*[:：]?\s*([^\n]*[A-Za-z][^\n]*)", text)
        chinese_lines = re.findall(r"(?:译文|Translation)\s*[:：]?\s*([^\n]*[\u3400-\u9fff][^\n]*)", text)
        for en, zh in zip(english_lines, chinese_lines):
            example_pairs.append({"en": en.strip(), "zh": zh.strip()})
        etymology_match = re.search(
            r"(?:词源|Etymology)\s*[:：]?\s*([^\n]+)", text, flags=re.IGNORECASE
        )
        entries.append(
            {
                "word": word,
                "etymology": etymology_match.group(1).strip() if etymology_match else None,
                "examples": example_pairs[:3],
            }
        )
        seen.add(word)
    return entries


def import_openetymology_epubs(db_path: Path, epub_paths: Iterable[Path]) -> int:
    connection = connect_database(db_path)
    imported = 0
    try:
        _insert_source(connection, DEFAULT_SOURCES[2])
        for epub_path in epub_paths:
            with zipfile.ZipFile(epub_path) as archive:
                for filename in archive.namelist():
                    if not filename.lower().endswith((".xhtml", ".html", ".htm")):
                        continue
                    html = archive.read(filename).decode("utf-8", errors="replace")
                    for entry in parse_openetymology_html(html):
                        row = connection.execute(
                            "SELECT id, etymology FROM words WHERE word = ? COLLATE NOCASE",
                            (entry["word"],),
                        ).fetchone()
                        if row is None:
                            continue
                        if entry.get("etymology") and not row["etymology"]:
                            connection.execute(
                                "UPDATE words SET etymology = ? WHERE id = ?",
                                (entry["etymology"], row["id"]),
                            )
                        for example in entry["examples"]:
                            connection.execute(
                                """
                                INSERT OR IGNORE INTO examples(word_id, en, zh, source_id)
                                VALUES(?, ?, ?, 'openetymology')
                                """,
                                (row["id"], example["en"], example["zh"]),
                            )
                        connection.execute(
                            """
                            INSERT OR IGNORE INTO word_sources(word_id, source_id)
                            VALUES(?, 'openetymology')
                            """,
                            (row["id"],),
                        )
                        imported += 1
        connection.commit()
        return imported
    finally:
        connection.close()


def import_wordnet_relations(db_path: Path, lexicon_spec: str = "oewn:2025") -> int:
    """Merge sense-scoped WordNet relations into an existing ECDICT database.

    The importer walks WordNet once and only stores relations for headwords
    already present in the dictionary database. This keeps the runtime database
    compact while preserving sense boundaries.
    """
    try:
        import wn
    except ImportError as exc:  # pragma: no cover - optional full-data path
        raise RuntimeError("wn is required for Open English WordNet imports") from exc

    try:
        wordnet = wn.Wordnet(lexicon_spec)
        # Accessing a known collection is a cheap way to detect a missing lexicon.
        next(iter(wordnet.lexicons()))
    except Exception:
        wn.download(lexicon_spec)
        wordnet = wn.Wordnet(lexicon_spec)

    connection = connect_database(db_path)
    imported = 0
    try:
        _insert_source(connection, DEFAULT_SOURCES[1])
        local_words = {
            row["word"].lower(): int(row["id"])
            for row in connection.execute("SELECT id, word FROM words")
        }
        for wn_word in wordnet.words():
            lemma = _wn_lemma(wn_word)
            word_id = local_words.get(lemma)
            if word_id is None:
                continue
            connection.execute(
                "INSERT OR IGNORE INTO word_sources(word_id, source_id) VALUES(?, 'oewn')",
                (word_id,),
            )
            for synset in wn_word.synsets():
                pos = str(getattr(synset, "pos", "") or "")
                definition_attr = getattr(synset, "definition", None)
                definition = definition_attr() if callable(definition_attr) else definition_attr
                sense = str(definition or "")
                synset_words = getattr(synset, "words", None)
                if callable(synset_words):
                    for related in synset_words():
                        target = _wn_lemma(related)
                        if target and target != lemma:
                            connection.execute(
                                """
                                INSERT OR IGNORE INTO relations(
                                    word_id, sense, part_of_speech, relation, target
                                ) VALUES(?, ?, ?, 'synonym', ?)
                                """,
                                (word_id, sense, pos, target),
                            )
                            imported += 1
            senses_attr = getattr(wn_word, "senses", None)
            if callable(senses_attr):
                for word_sense in senses_attr():
                    relations_attr = getattr(word_sense, "relations", None)
                    if not callable(relations_attr):
                        continue
                    sense_synset_attr = getattr(word_sense, "synset", None)
                    sense_synset = sense_synset_attr() if callable(sense_synset_attr) else None
                    sense_definition_attr = getattr(sense_synset, "definition", None)
                    relation_sense = (
                        str(sense_definition_attr() or "")
                        if callable(sense_definition_attr)
                        else ""
                    )
                    for relation_name, targets in relations_attr().items():
                        normalized_relation = {
                            "antonym": "antonym",
                            "derivation": "derived",
                            "derivationally_related_form": "derived",
                        }.get(str(relation_name))
                        if not normalized_relation:
                            continue
                        for target_sense in targets:
                            target_word_attr = getattr(target_sense, "word", None)
                            target_word = target_word_attr() if callable(target_word_attr) else target_sense
                            target = _wn_lemma(target_word)
                            if not target or target == lemma:
                                continue
                            connection.execute(
                                """
                                INSERT OR IGNORE INTO relations(
                                    word_id, sense, part_of_speech, relation, target
                                ) VALUES(?, ?, ?, ?, ?)
                                """,
                                (word_id, relation_sense, str(getattr(wn_word, "pos", "") or ""), normalized_relation, target),
                            )
                            imported += 1
            if imported and imported % 10000 == 0:
                connection.commit()
        connection.commit()
        return imported
    finally:
        connection.close()


def _wn_lemma(value: Any) -> str:
    lemma_attr = getattr(value, "lemma", None)
    lemma = lemma_attr() if callable(lemma_attr) else lemma_attr
    return str(lemma or "").replace("_", " ").lower()
