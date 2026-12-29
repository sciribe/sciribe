"""Checks what is shipped (PLAN.md Phase 12): no API keys and no personal names in any
file of the built app or installer. Names are compared by their SHA-256, so this
script doesn't name anyone itself.

    python packaging/scan_release.py FOLDER_OR_FILE..."""

import hashlib
import re
import sys
from pathlib import Path

KEYS = {
    "Anthropic key": re.compile(rb"sk-ant-[A-Za-z0-9_-]{20,}"),
    "OpenAI key": re.compile(rb"sk-(?:proj-)?[A-Za-z0-9_-]{40,}"),
    "Google key": re.compile(rb"AIza[0-9A-Za-z_-]{35}"),
    "xAI key": re.compile(rb"xai-[A-Za-z0-9]{40,}"),
    "OpenAlex key in a URL": re.compile(rb"api_key=[A-Za-z0-9]{16,}"),
}
# The first 16 hex digits of the SHA-256 of words that mustn't be shipped.
NAMES = {"98c237b9f6cba9e8", "a48af4c4bf218ff6", "9902348fd3466b24", "f3613a1c0584ea38"}
WORDS = re.compile(rb"[a-z0-9]{4,}|[a-z0-9-]+(?:\.[a-z0-9-]+)+")
SKIP = {".DS_Store"}


def _hash(word: bytes) -> str:
    return hashlib.sha256(word).hexdigest()[:16]


def scan(path: Path) -> list[str]:
    found: list[str] = []
    data = path.read_bytes()
    for name, pattern in KEYS.items():
        for match in pattern.finditer(data):
            found.append(f"{path}: {name} ({match.group()[:12]!r}…)")
    lower = data.lower()
    hashed = {_hash(word) for word in set(WORDS.findall(lower))}
    for word in hashed & NAMES:
        found.append(f"{path}: a personal name or address (hash {word})")
    return found


def main() -> int:
    problems: list[str] = []
    count = 0
    for root in map(Path, sys.argv[1:]):
        files = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file()]
        for path in files:
            if path.name in SKIP or path.is_symlink():
                continue
            count += 1
            problems += scan(path)
    for problem in problems:
        print("FAIL", problem)
    print(f"{count} files scanned: " + ("PASSED" if not problems else "FAILED"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
