SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    license TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word TEXT NOT NULL UNIQUE COLLATE NOCASE,
    lemma TEXT NOT NULL COLLATE NOCASE,
    phonetic TEXT,
    translation TEXT NOT NULL DEFAULT '',
    bnc INTEGER,
    contemporary INTEGER,
    collins INTEGER,
    oxford_3000 INTEGER NOT NULL DEFAULT 0,
    exam_tags TEXT NOT NULL DEFAULT '',
    etymology TEXT
);

CREATE TABLE IF NOT EXISTS meanings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    part_of_speech TEXT NOT NULL DEFAULT '',
    definition_en TEXT NOT NULL DEFAULT '',
    definition_zh TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS forms (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    value TEXT NOT NULL COLLATE NOCASE,
    UNIQUE(word_id, label, value)
);
CREATE INDEX IF NOT EXISTS forms_value_idx ON forms(value COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS roots (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    morpheme TEXT NOT NULL,
    root_type TEXT NOT NULL DEFAULT 'root',
    meaning TEXT NOT NULL DEFAULT '',
    origin TEXT,
    UNIQUE(word_id, morpheme)
);

CREATE TABLE IF NOT EXISTS relations (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    sense TEXT NOT NULL DEFAULT '',
    part_of_speech TEXT NOT NULL DEFAULT '',
    relation TEXT NOT NULL CHECK(relation IN ('synonym', 'antonym', 'derived')),
    target TEXT NOT NULL COLLATE NOCASE,
    UNIQUE(word_id, sense, part_of_speech, relation, target)
);

CREATE TABLE IF NOT EXISTS examples (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    en TEXT NOT NULL,
    zh TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(id),
    UNIQUE(word_id, en)
);

CREATE TABLE IF NOT EXISTS word_sources (
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES sources(id),
    PRIMARY KEY(word_id, source_id)
);

CREATE TABLE IF NOT EXISTS zh_terms (
    term TEXT NOT NULL,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    rank INTEGER NOT NULL DEFAULT 1000000,
    UNIQUE(term, word_id)
);
CREATE INDEX IF NOT EXISTS zh_terms_term_idx ON zh_terms(term);

CREATE VIRTUAL TABLE IF NOT EXISTS words_fts USING fts5(
    word,
    translation,
    content='words',
    content_rowid='id',
    tokenize='unicode61'
);
"""

