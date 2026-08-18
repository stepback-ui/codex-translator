from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "server"))

from app.importers import (  # noqa: E402
    build_fixture_database,
    import_ecdict,
    import_openetymology_epubs,
    import_wordnet_relations,
)


def git_blob_sha(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode()
    return hashlib.sha1(header + data).hexdigest()  # noqa: S324 - Git object checksum


def download_locked_file(
    repository: str,
    commit: str,
    path: str,
    expected_blob_sha: str,
    download_root: Path,
) -> Path:
    destination = download_root / repository.replace("/", "__") / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and git_blob_sha(destination.read_bytes()) == expected_blob_sha:
        print(f"cached  {repository}/{path}")
        return destination
    url = f"https://raw.githubusercontent.com/{repository}/{commit}/{path}"
    print(f"fetch   {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "codex-translator-data/0.1"})
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = response.read()
    actual = git_blob_sha(payload)
    if actual != expected_blob_sha:
        raise RuntimeError(
            f"checksum mismatch for {repository}/{path}: expected {expected_blob_sha}, got {actual}"
        )
    destination.write_bytes(payload)
    return destination


def build_full(db_path: Path, download_root: Path) -> None:
    lock_path = PROJECT_ROOT / "data" / "sources.lock.json"
    if not lock_path.exists():
        lock_path = PROJECT_ROOT / "data-sources.lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    sources = lock["sources"]

    ecdict = sources["ecdict"]
    ecdict_files = {
        item["path"]: download_locked_file(
            ecdict["repository"],
            ecdict["commit"],
            item["path"],
            item["gitBlobSha"],
            download_root,
        )
        for item in ecdict["files"]
    }
    count = import_ecdict(
        ecdict_files["ecdict.csv"],
        db_path,
        wordroot_path=ecdict_files["wordroot.txt"],
        force=True,
    )
    print(f"import  {count:,} ECDICT entries")

    oewn = sources["openEnglishWordNet"]
    import wn

    wn.config.data_directory = PROJECT_ROOT / "data" / "wn"
    relation_count = import_wordnet_relations(db_path, oewn["lexicon"])
    print(f"import  {relation_count:,} WordNet relations")

    etymology = sources["openEtymology"]
    epubs = [
        download_locked_file(
            etymology["repository"],
            etymology["commit"],
            item["path"],
            item["gitBlobSha"],
            download_root,
        )
        for item in etymology["files"]
    ]
    enriched = import_openetymology_epubs(db_path, epubs)
    print(f"import  {enriched:,} OpenEtymology entry fragments")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the translator's read-only dictionary database")
    parser.add_argument("--mode", choices=("fixture", "full"), default="fixture")
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "runtime" / "dictionary.sqlite3",
    )
    parser.add_argument(
        "--downloads",
        type=Path,
        default=PROJECT_ROOT / "data" / "downloads",
    )
    args = parser.parse_args()
    if args.mode == "fixture":
        build_fixture_database(
            PROJECT_ROOT / "data" / "fixtures" / "dictionary.fixture.json",
            args.output,
        )
        print(f"created fixture database at {args.output}")
    else:
        build_full(args.output, args.downloads)
        print(f"created full database at {args.output}")


if __name__ == "__main__":
    main()
