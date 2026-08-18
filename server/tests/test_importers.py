from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

from app.importers import (
    build_fixture_database,
    import_ecdict,
    parse_exchange,
    parse_openetymology_html,
)


def test_fixture_database_contains_expected_indexes(settings) -> None:
    build_fixture_database(settings.fixture_path, settings.db_path)
    with sqlite3.connect(settings.db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM words").fetchone()[0] >= 10
        assert connection.execute(
            "SELECT COUNT(*) FROM words_fts WHERE words_fts MATCH 'trans*'"
        ).fetchone()[0] == 2


def test_exchange_parser_returns_lemma_and_forms() -> None:
    lemma, forms = parse_exchange("0:go/p:went/d:gone/i:going/3:goes")
    assert lemma == "go"
    assert {form["label"] for form in forms} >= {"Lemma", "过去式", "过去分词"}


def test_minimal_ecdict_import_and_root_reverse_mapping(tmp_path: Path) -> None:
    csv_path = tmp_path / "mini.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "word", "phonetic", "definition", "translation", "pos", "collins",
                "oxford", "tag", "bnc", "frq", "exchange",
            ],
        )
        writer.writeheader()
        writer.writerow({
            "word": "testing",
            "phonetic": "testɪŋ",
            "definition": "the act of performing a test",
            "translation": "n. 测试；检验",
            "pos": "n:100",
            "collins": "2",
            "oxford": "0",
            "tag": "cet4",
            "bnc": "5000",
            "frq": "4000",
            "exchange": "0:test/1:i",
        })
    roots_path = tmp_path / "roots.json"
    roots_path.write_text(json.dumps({
        "test": {
            "root": "test",
            "class": "root",
            "meaning": "witness",
            "origin": "Latin",
            "example": ["testing"],
        }
    }), encoding="utf-8")
    db_path = tmp_path / "full.sqlite3"
    assert import_ecdict(csv_path, db_path, wordroot_path=roots_path) == 1
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT lemma FROM words").fetchone()[0] == "test"
        assert connection.execute("SELECT morpheme FROM roots").fetchone()[0] == "test"
        assert connection.execute(
            "SELECT COUNT(*) FROM zh_terms WHERE term IN ('测试', '检验')"
        ).fetchone()[0] == 2


def test_openetymology_parser_skips_invented_content() -> None:
    html = """
    <article class="entry">
      <h2 data-word="translate">translate</h2>
      <p>词源：Latin translatus, carried across</p>
      <p>例句：Please translate this note.</p>
      <p>译文：请翻译这张便条。</p>
    </article>
    """
    entries = parse_openetymology_html(html)
    assert entries == [{
        "word": "translate",
        "etymology": "Latin translatus, carried across",
        "examples": [{"en": "Please translate this note.", "zh": "请翻译这张便条。"}],
    }]
    assert parse_openetymology_html("<p>no labelled entry here</p>") == []

