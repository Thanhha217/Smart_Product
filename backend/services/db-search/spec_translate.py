"""English for the shops' spec rows (product_spec, T7): group names, keys and values.

The shops write their spec tables in Vietnamese. In English mode the "Inside the machine" box
shows them in English, from a translation table committed to the repo
(spec_translations_vi_en.json): no translation service is called at run time.

Numbers never pass through the translation (project rule 3). Every token that holds a digit
("8GB", "1,36", "i5-1235U", "2.4") is replaced by a placeholder before translating, the table
maps Vietnamese text with placeholders to English text with the same placeholders, and the
original tokens are put back afterwards:

    "Nặng 1.36 kg"  ->  "Nặng ⟦0⟧ kg"  --table-->  "Weighs ⟦0⟧ kg"  ->  "Weighs 1.36 kg"

So a value with new numbers but a known wording ("Nặng 2.1 kg") is translated too. A value
whose whole text is not in the table is translated piece by piece (pieces split on , ; | and
new lines). What is left untranslated is listed by spec_translate_tools.py (missing).

The parsed numbers (`normalized`) and the part a row belongs to are computed on the Vietnamese
originals, before translating (spec_api.build).
Pure Python: tests/test_spec_translate.py.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

TABLE_PATH = Path(__file__).resolve().parent / "spec_translations_vi_en.json"

# letters that only Vietnamese uses here (precomposed, after NFC)
VI_LETTERS = set("àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ")
# Vietnamese words the shops sometimes write without accents (staging data 08/12/2026):
# "Jack tai nghe", "Cao 511 mm", "Ngang 45mm", "Loa trong", "Xanh", "Cam - Cam", "1 khe 8 GB"…
UNACCENTED_VI = re.compile(
    r"(?i)\b(?:tai nghe|cao|ngang|loa|xanh|cam|cong|sau|quay|phim|thanh|khe|trong|xoay|xem|kem|anh)\b"
    r"|^\s*pin\b(?!\s*pogo)")

_PH = "⟦{}⟧"
PLACEHOLDER = re.compile(r"⟦(\d+)⟧")
# a token holding a digit: optional ASCII letters glued in front ("i5", "RTX4050", "LPDDR5X"),
# then digits, letters and decimal separators ("1,36", "2.4GHz", "1920x1080")
_TOKEN = re.compile(r"(?:(?<!\w)[A-Za-z]+)?\d(?:[A-Za-z0-9]|[.,](?=\d))*")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_SPLIT = re.compile(r"(\s*[,;|\n]\s*)")


def nfc(text) -> str:
    return unicodedata.normalize("NFC", str(text or ""))


def tidy(text) -> str:
    """NFC, single spaces inside a line, trimmed (the form the table keys are stored in)."""
    lines = [" ".join(line.split()) for line in nfc(text).split("\n")]
    return "\n".join(line for line in lines if line)


def has_vi(text) -> bool:
    return any(ch in VI_LETTERS for ch in nfc(text).lower())


def needs_translation(text) -> bool:
    return has_vi(text) or bool(UNACCENTED_VI.search(nfc(text)))


def mask(text: str) -> tuple[str, list[str]]:
    """'Nặng 1.36 kg, 2 thanh' -> ('Nặng ⟦0⟧ kg, ⟦1⟧ thanh', ['1.36', '2']).
    Letters glued after a number stay in the token only when they are ASCII and end the word:
    in '2năm' only '2' is a token."""
    tokens: list[str] = []
    out, last = [], 0
    for m in _TOKEN.finditer(text):
        tok, end = m.group(0), m.end()
        if end < len(text) and text[end].isalpha() and not text[end].isascii():
            # trim the ASCII letters that begin a Vietnamese word ("2n" of "2năm")
            trimmed = re.sub(r"[A-Za-z]+$", "", tok)
            end -= len(tok) - len(trimmed)
            tok = trimmed
            if not re.search(r"\d", tok):
                continue
        out.append(text[last:m.start()])
        out.append(_PH.format(len(tokens)))
        tokens.append(tok)
        last = end
    out.append(text[last:])
    return "".join(out), tokens


def unmask(template: str, tokens: list[str]) -> str:
    return PLACEHOLDER.sub(lambda m: tokens[int(m.group(1))], template)


def renumber(template: str) -> tuple[str, list[int]]:
    """A piece cut out of a longer template, with its placeholders counted again from 0:
    ('⟦3⟧ GB', [3]) -> ('⟦0⟧ GB', [3])."""
    order: list[int] = []

    def sub(m):
        order.append(int(m.group(1)))
        return _PH.format(len(order) - 1)
    return PLACEHOLDER.sub(sub, template), order


@lru_cache(maxsize=1)
def load_table(path: str | None = None) -> dict:
    data = json.loads(Path(path or TABLE_PATH).read_text(encoding="utf-8"))
    return {tidy(k): v for k, v in data["entries"].items()}


def table_version(path: str | None = None) -> str | None:
    return json.loads(Path(path or TABLE_PATH).read_text(encoding="utf-8")).get("version")


def _lookup(template: str, table: dict) -> str | None:
    en = table.get(template)
    if en is None and template.endswith(":"):        # TGDĐ phone keys end with ":"
        en = table.get(template.rstrip(" :"))
    return en


def translate_full(text, table: dict | None = None) -> tuple[str, bool]:
    """(English, complete). complete is False when some piece that needs translating is not in
    the table; that piece is then left as the shop wrote it."""
    if text is None:
        return text, True
    table = load_table() if table is None else table
    clean = tidy(text)
    if not clean:
        return str(text), True
    template, tokens = mask(clean)
    en = _lookup(template, table)
    if en is not None:
        return unmask(en, tokens), True
    if not needs_translation(clean):
        return str(text).strip(), True
    # piece by piece: "Wi-Fi 6, Bluetooth ⟦1⟧, Định vị GPS" -> three lookups
    complete, out = True, []
    for i, piece in enumerate(_SPLIT.split(template)):
        if i % 2 == 1 or not piece:                       # a separator, kept as it is
            out.append(piece)
            continue
        local, order = renumber(piece)
        piece_tokens = [tokens[j] for j in order]
        en = _lookup(local, table)
        if en is not None:
            out.append(unmask(en, piece_tokens))
        else:
            original = unmask(local, piece_tokens)
            complete = complete and not needs_translation(original)
            out.append(original)
    return "".join(out), complete


def translate(text, table: dict | None = None) -> str:
    return translate_full(text, table)[0]


def numbers(text) -> list[str]:
    """The numbers written in a text, sorted (a multiset to compare a translation with)."""
    return sorted(NUMBER.findall(nfc(text)))


def check_pair(vi_template: str, en_template: str) -> list[str]:
    """Problems of one table entry (empty list = fine)."""
    problems = []
    if not str(en_template or "").strip():
        return ["empty"]
    want = sorted(PLACEHOLDER.findall(vi_template))
    got = sorted(PLACEHOLDER.findall(en_template))
    if want != got:
        problems.append(f"placeholders {want} != {got}")
    if re.search(r"\d", PLACEHOLDER.sub("", en_template)):
        problems.append("digits written outside placeholders")
    if has_vi(en_template):
        problems.append("Vietnamese letters left")
    elif UNACCENTED_VI.search(PLACEHOLDER.sub("", en_template)):
        problems.append("unaccented Vietnamese word left")
    return problems


def check_string(vi_text: str, table: dict | None = None) -> list[str]:
    """Problems of the English shown for one source string."""
    en, complete = translate_full(vi_text, table)
    problems = [] if complete else ["not in the table"]
    if numbers(en) != numbers(tidy(vi_text)):
        problems.append(f"numbers {numbers(vi_text)} != {numbers(en)}")
    if complete and needs_translation(en):
        problems.append("Vietnamese left")
    return problems
