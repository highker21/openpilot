import json
import re
import string
import struct
from importlib.resources import as_file
from pathlib import Path


from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.translations.potools import parse_po
from openpilot.system.ui.lib.application import FONT_DIR, NOTO_FONTS
from openpilot.system.ui.lib.multilang import FONT_FALLBACK_LANGUAGES, LANGUAGES_FILE, TRANSLATIONS_DIR

PERCENT_PLACEHOLDER_RE = re.compile(r"%(?:n|\d+)")
BAD_ENTITY_RE = re.compile(r'@(\w+);')
LINE_NUMBER_REF_RE = re.compile(r'^#:\s+.+:\d+(?:\s|$)')
FORMATTER = string.Formatter()
PO_DIR = Path(str(TRANSLATIONS_DIR))

with LANGUAGES_FILE.open(encoding='utf-8') as f:
  TRANSLATION_LANGUAGES = json.load(f)


def extract_placeholders(text: str) -> list[str]:
  placeholders = PERCENT_PLACEHOLDER_RE.findall(text)

  try:
    parsed = list(FORMATTER.parse(text))
  except ValueError as e:
    raise AssertionError(f"invalid brace formatting in {text!r}: {e}") from e

  for _, field_name, format_spec, conversion in parsed:
    if field_name is None:
      continue

    token = "{"
    token += field_name
    if conversion:
      token += f"!{conversion}"
    if format_spec:
      token += f":{format_spec}"
    token += "}"
    placeholders.append(token)

  return sorted(placeholders)


def load_po_text(po_path: Path) -> str:
  return po_path.read_text(encoding='utf-8')


def font_codepoints(font_path: Path) -> set[int]:
  """dp: codepoints mapped by a TTF/OTF cmap (formats 4 and 12), no fontTools needed."""
  data = font_path.read_bytes()
  num_tables = struct.unpack_from(">H", data, 4)[0]
  cmap = next(off for tag, _, off, _ in (struct.unpack_from(">4sIII", data, 12 + 16 * i) for i in range(num_tables)) if tag == b"cmap")
  codepoints: set[int] = set()
  for i in range(struct.unpack_from(">H", data, cmap + 2)[0]):
    platform, encoding, sub = struct.unpack_from(">HHI", data, cmap + 4 + 8 * i)
    if (platform, encoding) not in ((3, 1), (3, 10), (0, 3), (0, 4)):
      continue
    st = cmap + sub
    fmt = struct.unpack_from(">H", data, st)[0]
    if fmt == 4:
      n = struct.unpack_from(">H", data, st + 6)[0] // 2
      ends = struct.unpack_from(f">{n}H", data, st + 14)
      starts = struct.unpack_from(f">{n}H", data, st + 16 + 2 * n)
      deltas = struct.unpack_from(f">{n}h", data, st + 16 + 4 * n)
      ro_base = st + 16 + 6 * n
      offsets = struct.unpack_from(f">{n}H", data, ro_base)
      for k in range(n):
        for c in range(starts[k], ends[k] + 1):
          if c == 0xFFFF:
            continue
          if offsets[k] == 0:
            gid = (c + deltas[k]) & 0xFFFF
          else:
            gid = struct.unpack_from(">H", data, ro_base + 2 * k + offsets[k] + 2 * (c - starts[k]))[0]
            gid = (gid + deltas[k]) & 0xFFFF if gid else 0
          if gid:
            codepoints.add(c)
    elif fmt == 12:
      for g in range(struct.unpack_from(">I", data, st + 12)[0]):
        start, end, _ = struct.unpack_from(">III", data, st + 16 + 12 * g)
        codepoints.update(range(start, end + 1))
  return codepoints


class TestTranslations(OpenpilotTestCase):
  @parameterized.expand(sorted(TRANSLATION_LANGUAGES.values()))
  def test_translation_file_exists(self, language_code: str):
    po_path = PO_DIR / f"app_{language_code}.po"
    assert po_path.exists(), f"missing translation file: {po_path}"

  @parameterized.expand(sorted(PO_DIR.glob("app_*.po")), ids=lambda p: p.name)
  def test_translation_placeholders_are_preserved(self, po_path: Path):
    _, entries = parse_po(po_path)
    language = po_path.stem.removeprefix("app_")

    for entry in entries:
      source_placeholders = extract_placeholders(entry.msgid)

      if entry.is_plural:
        plural_placeholders = extract_placeholders(entry.msgid_plural)
        message = (
          f"{language}: source plural placeholders do not match singular for "
          + f"{entry.msgid!r}: {source_placeholders} vs {plural_placeholders}"
        )
        assert plural_placeholders == source_placeholders, message

        for idx, msgstr in sorted(entry.msgstr_plural.items()):
          if not msgstr:
            continue

          translated_placeholders = extract_placeholders(msgstr)
          message = (
            f"{language}: plural form {idx} changes placeholders for {entry.msgid!r}: "
            + f"expected {source_placeholders}, got {translated_placeholders}"
          )
          assert translated_placeholders == source_placeholders, message
      else:
        if not entry.msgstr:
          continue

        translated_placeholders = extract_placeholders(entry.msgstr)
        message = (
          f"{language}: translation changes placeholders for {entry.msgid!r}: "
          + f"expected {source_placeholders}, got {translated_placeholders}"
        )
        assert translated_placeholders == source_placeholders, message

  @parameterized.expand(sorted(PO_DIR.glob("app_*.po")), ids=lambda p: p.name)
  def test_translation_refs_do_not_include_line_numbers(self, po_path: Path):
    for line in load_po_text(po_path).splitlines():
      assert not LINE_NUMBER_REF_RE.match(line), (
        f"{po_path.name}: line-number source reference found: {line}"
      )

  @parameterized.expand(sorted(PO_DIR.glob("app_*.po")), ids=lambda p: p.name)
  def test_translation_entities_are_valid(self, po_path: Path):
    matches = BAD_ENTITY_RE.findall(load_po_text(po_path))
    assert not matches, (
      f"{po_path.name}: found '@...;' entity typo(s): {', '.join(sorted(set(matches)))}"
    )

  @parameterized.expand(sorted(FONT_FALLBACK_LANGUAGES))
  def test_fallback_font_covers_translation(self, language_code: str):
    # dp: the bundled Noto fonts are subsets; a translated character missing from the subset renders blank on device
    _, entries = parse_po(PO_DIR / f"app_{language_code}.po")
    chars = set()
    for entry in entries:
      chars.update(entry.msgstr)
      for msgstr in entry.msgstr_plural.values():
        chars.update(msgstr)
    with as_file(FONT_DIR) as font_dir:
      covered = font_codepoints(Path(font_dir) / NOTO_FONTS[language_code])
    missing = sorted(c for c in chars if ord(c) > 127 and ord(c) not in covered)
    assert not missing, f"{NOTO_FONTS[language_code]} is missing glyphs for {language_code}: {''.join(missing)}"
