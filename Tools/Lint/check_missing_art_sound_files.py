"""Flags art/sound file references in XML that don't resolve to a real file.

Units, buildings, civilizations, and other info types carry ART/sound define
tags that point at a file path. If the referenced file doesn't actually exist,
the result is a pink/missing-texture unit, a silent sound, or similar - this
script walks those reference chains statically and reports the dead ends.

Scope and known limitations (see GitHub issue #890):
- Art: searches UnpackedArt/ (the real, unpacked source of truth for most
  assets) case-insensitively. It does NOT look inside the 5 packed .FPK
  archives in Assets/ - they're fully opaque (zero readable strings even in
  a 268MB archive) and PakBuild.exe (the only tool that unpacks them) didn't
  produce usable output when tried here, so references that are only
  FPK-packed (not present as loose files) will be false positives.
- Button/VarietyButton tags can hold either a plain path, or BTS's
  comma-separated atlas format ",IconPath,AtlasPath,Row,Col". Empirically,
  when an atlas is given the individual IconPath is never present as a loose
  file (confirmed across every sample checked) - only the AtlasPath actually
  gets rendered - so IconPath is never checked, only AtlasPath. Atlas files
  themselves are heavily FPK-only in practice (e.g. Buildings_Atlas.dds,
  NextWar_Atlas.dds don't exist as loose files at all), so atlas-path misses
  are reported in a SEPARATE, explicitly lower-confidence section rather
  than mixed in with the reliable findings.
- Movie files (.bik) are skipped entirely since none exist as loose files in
  this repo at all (excluded from source control) - every single one would
  otherwise be a guaranteed, meaningless false positive.
- Sound: searches Assets/Sounds/ (all real sound assets are loose files
  here, no FPK involved) trying both real extensions in use (.mp3, .wav)
  case-insensitively, since the XML <Filename> tags never include one. A large
  fraction of AudioDefines.xml's SoundIDs are never referenced by any
  Audio2DScripts/Audio3DScripts/AudioSoundscapeScripts entry at all, so a
  missing file for one of those can never actually misfire in-game - it's
  reported separately as "orphaned" (a cleanup candidate per the issue's
  second ask) rather than mixed in with SoundIDs something will really play.

Usage: python Tools/Lint/check_missing_art_sound_files.py
Exit code is non-zero if anything was flagged in the high-confidence sections.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

PLAIN_ART_TAGS = (
    "NIF", "KFM", "SHADERNIF", "NoShaderNIF", "ShadowNIF", "BackgroundKFM",
    "Texture", "ModelFile", "LateModelFile", "Path",
)
BUTTON_TAGS = ("Button", "VarietyButton")
ALL_ART_TAGS = PLAIN_ART_TAGS + BUTTON_TAGS
ART_PATTERN = re.compile(
    r"<(" + "|".join(ALL_ART_TAGS) + r")>\s*([^<\s][^<]*?)\s*</(?:" + "|".join(ALL_ART_TAGS) + r")>"
)
SOUND_DATA_PATTERN = re.compile(r"<SoundData>(.*?)</SoundData>", re.DOTALL)
SOUND_ID_PATTERN = re.compile(r"<SoundID>\s*([^<\s][^<]*?)\s*</SoundID>")
SOUND_FILENAME_PATTERN = re.compile(r"<Filename>\s*([^<\s][^<]*?)\s*</Filename>")
SOUND_EXTENSIONS = (".mp3", ".wav")

Reference = Tuple[Path, int]
ReferenceMap = Dict[str, List[Reference]]


def _root_path() -> Path:
    return Path(__file__).resolve().parents[2]


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_bytes().decode("latin-1")


def _index_real_files(root: Path) -> Set[str]:
    """Lowercased, forward-slashed paths relative to root, for case-insensitive lookup."""
    index: Set[str] = set()
    for path in root.rglob("*"):
        if path.is_file():
            index.add(path.relative_to(root).as_posix().lower())
    return index


def _collect_art_references(root: Path) -> Tuple[ReferenceMap, ReferenceMap]:
    """Returns (plain references, atlas-path references) - see module docstring."""
    plain: ReferenceMap = defaultdict(list)
    atlas: ReferenceMap = defaultdict(list)
    for path in (root / "Assets" / "XML" / "Art").rglob("*.xml"):
        text = _read_text(path)
        for line_num, line in enumerate(text.splitlines(), start=1):
            for _tag, raw_value in ART_PATTERN.findall(line):
                value = raw_value.strip()
                if "," in value:
                    # Atlas format isn't limited to Button/VarietyButton - Path (used by
                    # InterfaceArtInfo) carries it too. See module docstring.
                    fields = value.split(",")
                    if len(fields) >= 3 and fields[2].strip():
                        atlas[fields[2].strip()].append((path, line_num))
                    continue
                if value.lower().endswith(".bik"):
                    continue  # Movies: never present as loose files in this repo, see docstring.
                plain[value].append((path, line_num))
    return plain, atlas


def _collect_sound_references(root: Path) -> Tuple[ReferenceMap, Dict[str, str]]:
    """Returns (filename -> [(file, line)], filename -> owning SoundID)."""
    references: ReferenceMap = defaultdict(list)
    filename_to_sound_id: Dict[str, str] = {}
    path = root / "Assets" / "XML" / "Audio" / "AudioDefines.xml"
    text = _read_text(path)
    for block_match in SOUND_DATA_PATTERN.finditer(text):
        block = block_match.group(1)
        filename_match = SOUND_FILENAME_PATTERN.search(block)
        if not filename_match:
            continue
        value = filename_match.group(1).strip()
        line_num = text.count("\n", 0, block_match.start() + filename_match.start()) + 1
        references[value].append((path, line_num))
        sound_id_match = SOUND_ID_PATTERN.search(block)
        if sound_id_match:
            filename_to_sound_id[value] = sound_id_match.group(1).strip()
    return references, filename_to_sound_id


def _collect_live_sound_ids(root: Path) -> Set[str]:
    """SoundIDs actually referenced by a script, i.e. something that would really play them."""
    live: Set[str] = set()
    for name in ("Audio2DScripts.xml", "Audio3DScripts.xml", "AudioSoundscapeScripts.xml"):
        path = root / "Assets" / "XML" / "Audio" / name
        if path.exists():
            live |= set(SOUND_ID_PATTERN.findall(_read_text(path)))
    return live


def _art_resolves(value: str, index: Set[str]) -> bool:
    return value.lower() in index


def _sound_resolves(value: str, index: Set[str]) -> bool:
    lowered = value.lower()
    return any((lowered + ext) in index for ext in SOUND_EXTENSIONS)


def _print_missing(title: str, missing: List[str], references: ReferenceMap, root: Path) -> None:
    max_examples = 5
    print(f"--- {title} ---")
    for value in missing:
        locations = references[value]
        print(f"{value}  ({len(locations)} reference{'s' if len(locations) != 1 else ''})")
        for path, line_num in locations[:max_examples]:
            print(f"    {path.relative_to(root)}:{line_num}")
        if len(locations) > max_examples:
            print(f"    ... and {len(locations) - max_examples} more")


def main() -> int:
    root = _root_path()

    # A reference like "Art/Units/X.nif" is written relative to whatever root holds
    # the "Art/" folder. UnpackedArt/ already has an "art" subfolder, so its own
    # relative paths match references directly; Assets/art/ IS that folder, so its
    # relative paths need an "art/" prefix added to land in the same namespace.
    art_index = _index_real_files(root / "UnpackedArt")
    art_index |= {"art/" + p for p in _index_real_files(root / "Assets" / "art")}

    # A reference like "Sounds/Units/Foo" is written relative to Assets/.
    sound_index = {"sounds/" + p for p in _index_real_files(root / "Assets" / "Sounds")}

    plain_art_references, atlas_references = _collect_art_references(root)
    sound_references, filename_to_sound_id = _collect_sound_references(root)
    live_sound_ids = _collect_live_sound_ids(root)

    missing_art = sorted(v for v in plain_art_references if not _art_resolves(v, art_index))
    missing_atlases = sorted(v for v in atlas_references if not _art_resolves(v, art_index))
    all_missing_sound = [v for v in sound_references if not _sound_resolves(v, sound_index)]
    missing_sound_live = sorted(
        v for v in all_missing_sound if filename_to_sound_id.get(v) in live_sound_ids
    )
    missing_sound_orphaned = sorted(v for v in all_missing_sound if v not in missing_sound_live)

    if not missing_art and not all_missing_sound and not missing_atlases:
        print(f"All {len(plain_art_references)} art references, {len(atlas_references)} "
              f"atlas references, and {len(sound_references)} sound references resolve.")
        return 0

    sections_printed = False
    if missing_art:
        _print_missing("Missing art files", missing_art, plain_art_references, root)
        sections_printed = True
    if missing_sound_live:
        if sections_printed:
            print()
        _print_missing(
            "Missing sound files (actually played by something - SoundID is used by a script)",
            missing_sound_live, sound_references, root,
        )
        sections_printed = True
    if missing_sound_orphaned:
        if sections_printed:
            print()
        _print_missing(
            "Missing sound files, but SoundID is never referenced by any script "
            "(harmless dead catalog entry, not a live bug - candidate for cleanup per #890's "
            "second ask, not the \"missing file\" ask)",
            missing_sound_orphaned, sound_references, root,
        )
        sections_printed = True
    if missing_atlases:
        if sections_printed:
            print()
        _print_missing(
            "Missing atlas files (LOW CONFIDENCE - atlases are heavily FPK-packed, "
            "many of these are likely false positives, see docstring)",
            missing_atlases, atlas_references, root,
        )

    print(f"\n{len(missing_art)} art reference(s), {len(missing_sound_live)} live sound "
          f"reference(s), and {len(missing_sound_orphaned)} orphaned sound reference(s) "
          f"don't resolve to a real file (plus {len(missing_atlases)} low-confidence atlas misses).")
    return 1 if (missing_art or missing_sound_live) else 0


if __name__ == "__main__":
    sys.exit(main())
