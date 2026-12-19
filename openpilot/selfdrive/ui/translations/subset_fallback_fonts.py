#!/usr/bin/env python3
"""
dp: re-subset the bundled Noto fallback fonts so they cover every character in the matching translation.

The fonts in selfdrive/assets/fonts are subsets of Noto Sans CJK 2.004. Adding a translation with a new character
needs a re-subset, or that character renders blank on device (test_fallback_font_covers_translation catches it).
Keeps every glyph already in the subset and adds what the .po file uses. Needs fontTools and the full fonts:
  https://github.com/notofonts/noto-cjk/tree/main/Sans/OTF
Usage: subset_fallback_fonts.py <dir with full NotoSansCJK??-Regular.otf> [language ...]
"""
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

from openpilot.system.ui.lib.application import NOTO_FONTS
from openpilot.system.ui.lib.multilang import TRANSLATIONS_DIR

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"


def resubset(full_dir: Path, language: str) -> None:
  name = NOTO_FONTS[language]
  bundled = FONT_DIR / name
  keep = set(TTFont(bundled).getBestCmap())
  keep |= {ord(c) for c in Path(str(TRANSLATIONS_DIR), f"app_{language}.po").read_text(encoding="utf-8") if ord(c) > 127}

  font = TTFont(full_dir / name)
  absent = sorted(chr(c) for c in keep if c not in font.getBestCmap())
  if absent:
    raise SystemExit(f"{name}: full font lacks {''.join(absent)}")

  opts = subset.Options()
  opts.layout_features = ["*"]
  opts.name_IDs = ["*"]
  opts.name_legacy = True
  opts.name_languages = ["*"]
  opts.notdef_outline = True
  subsetter = subset.Subsetter(opts)
  subsetter.populate(unicodes=keep)
  subsetter.subset(font)
  font.save(bundled)
  print(f"{name}: {len(keep)} codepoints, {bundled.stat().st_size} bytes")


if __name__ == "__main__":
  if len(sys.argv) < 2:
    raise SystemExit(__doc__)
  for lang in sys.argv[2:] or ["zh-CHT", "zh-CHS"]:
    resubset(Path(sys.argv[1]), lang)
