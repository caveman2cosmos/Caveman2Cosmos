"""Flags TXT_KEY_* text references with no matching definition anywhere.

Units, buildings, civics, events, Python screens, and some C++ code all
reference text keys (TXT_KEY_FOO) that are supposed to be defined somewhere
in a Civ4GameText XML file. If a key gets renamed/removed on one side but not
the other, the game silently falls back to displaying the raw key string
instead of real text - this script catches that mismatch statically instead.

Scope: this only checks TXT_KEY_* keys (the general gDLL.getText() lookup
convention). It deliberately does NOT cover the separate AI_DIPLO_* diplomacy
response key convention, which is looked up through different machinery.

Known limitation: a key that's only ever assembled dynamically at runtime
(e.g. "TXT_KEY_UNIT_" + unitType, or a %-formatted key) will never appear as
a literal substring anywhere, so this script can't see it as "referenced" -
it can only find mismatches for keys that appear as a literal string. The
reverse case - a literal *prefix* of such a dynamic construction appearing by
itself (e.g. bare "TXT_KEY_UNIT_" with nothing after it) - is detected and
filtered out automatically: if what looks like a missing key is a prefix of
some real defined key, it's reported separately as a likely prefix fragment
instead of a broken reference.

Usage: python Tools/Lint/check_missing_text_keys.py
Exit code is non-zero if anything was flagged.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

#  Real key names in this codebase can contain non-ASCII letters (transliterated
#  proper nouns), hyphens (e.g. "TAKHT-ISANGIN"), and periods (e.g. "DR._KISSINGER"),
#  not just plain [A-Za-z0-9_] - matched with \w (unicode-aware) plus '.' and '-'.
#  The '.'/'-' are only allowed *between* word-char runs (never trailing), so a
#  sentence-ending period right after a key mention in a comment isn't absorbed
#  into the match. A negative lookbehind stops "CHANGED_TXT_KEY_FOO" (a
#  deliberately-retired key name) from matching the inner "TXT_KEY_FOO".
_KEY_BODY = r"TXT_KEY_\w+(?:[.-]\w+)*"
KEY_PATTERN = re.compile(r"(?<!\w)" + _KEY_BODY, re.UNICODE)
DEFINITION_PATTERN = re.compile(r"<Tag>(" + _KEY_BODY + r")</Tag>", re.UNICODE)

# (root-relative-to-repo-root, glob, is_definition_source)
DEFINITION_SOURCES = (
    ("Assets", "**/*.xml"),
)
REFERENCE_SOURCES = (
    ("Assets", "**/*.xml"),
    ("Assets", "**/*.py"),
    ("PrivateMaps", "**/*.py"),
    ("Sources", "**/*.cpp"),
    ("Sources", "**/*.h"),
)


def _root_path() -> Path:
    return Path(__file__).resolve().parents[2]


def _iter_files(sources: Tuple[Tuple[str, str], ...]) -> List[Path]:
    root = _root_path()
    files: List[Path] = []
    seen: Set[Path] = set()
    for folder, pattern in sources:
        for path in (root / folder).glob(pattern):
            if path not in seen:
                seen.add(path)
                files.append(path)
    return files


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_bytes().decode("latin-1")


def _collect_definitions() -> Set[str]:
    defined: Set[str] = set()
    for path in _iter_files(DEFINITION_SOURCES):
        for match in DEFINITION_PATTERN.finditer(_read_text(path)):
            defined.add(match.group(1))
    return defined


def _collect_references() -> Dict[str, List[Tuple[Path, int]]]:
    references: Dict[str, List[Tuple[Path, int]]] = defaultdict(list)
    for path in _iter_files(REFERENCE_SOURCES):
        text = _read_text(path)
        for line_num, line in enumerate(text.splitlines(), start=1):
            for match in KEY_PATTERN.finditer(line):
                references[match.group(0)].append((path, line_num))
    return references


def _print_group(title: str, keys: List[str], references: Dict[str, List[Tuple[Path, int]]], root: Path) -> None:
    max_examples = 5
    print(f"--- {title} ---")
    for key in keys:
        locations = references[key]
        print(f"{key}  ({len(locations)} reference{'s' if len(locations) != 1 else ''})")
        for path, line_num in locations[:max_examples]:
            print(f"    {path.relative_to(root)}:{line_num}")
        if len(locations) > max_examples:
            print(f"    ... and {len(locations) - max_examples} more")


def main() -> int:
    defined = _collect_definitions()
    references = _collect_references()

    unresolved = sorted(key for key in references if key not in defined)
    missing = [key for key in unresolved if not any(d.startswith(key) for d in defined)]
    prefix_fragments = [key for key in unresolved if key not in missing]

    if not unresolved:
        print(f"All {len(references)} referenced text keys resolve ({len(defined)} keys defined).")
        return 0

    root = _root_path()
    if missing:
        _print_group("Missing definitions (likely broken)", missing, references, root)
    if prefix_fragments:
        if missing:
            print()
        _print_group("Likely dynamic-construction prefixes (not flagged as broken)", prefix_fragments, references, root)

    print(f"\n{len(missing)} referenced text key(s) have no matching definition "
          f"({len(prefix_fragments)} additional likely dynamic-construction prefixes, not counted as errors).")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
