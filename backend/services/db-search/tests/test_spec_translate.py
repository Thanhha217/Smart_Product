"""English for the shops' spec rows: numbers never pass through the translation, the committed table
passes its own checker, and /products/{id}/specs?lang=en keeps the parsed numbers and the parts
worked out on the Vietnamese. The small tables inside single tests are made up to pin one rule each."""
import json
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.modules.setdefault("sqlmodel", types.SimpleNamespace(Session=None, text=None))

from spec_api import build  # noqa: E402
from spec_translate import (TABLE_PATH, check_pair, check_string, load_table, mask, needs_translation,  # noqa: E402
                            numbers, translate, translate_full, unmask)
import spec_translate_tools as tools  # noqa: E402

TABLE = {
    "Nặng ⟦0⟧ kg": "Weighs ⟦0⟧ kg",
    "Màn hình": "Screen",
    "Kích thước màn hình": "Screen size",
    "Trung Quốc": "China",
    "Sạc nhanh ⟦0⟧": "Fast charging ⟦0⟧",
    "Định vị GPS": "GPS positioning",
    "Bộ nhớ RAM, Ổ cứng": "RAM, Storage",
    "RAM": "RAM",
    "Sản xuất tại": "Made in",
    "Màn hình rộng": "Wide screen",
}


# ------------------------------------------------------------------ masking (project rule 3)
def test_every_number_becomes_a_placeholder_and_comes_back():
    template, tokens = mask("Nặng 1.36 kg, i5-1235U, 2 x 16GB, 1,36")
    assert template == "Nặng ⟦0⟧ kg, ⟦1⟧-⟦2⟧, ⟦3⟧ x ⟦4⟧, ⟦5⟧"
    assert tokens == ["1.36", "i5", "1235U", "2", "16GB", "1,36"]
    assert unmask(template, tokens) == "Nặng 1.36 kg, i5-1235U, 2 x 16GB, 1,36"


def test_a_vietnamese_word_glued_to_a_number_is_not_cut():
    assert mask("2năm") == ("⟦0⟧năm", ["2"])
    assert mask("Nặng1.36kg") == ("Nặng⟦0⟧", ["1.36kg"])


def test_a_template_has_no_digit_left():
    import re
    template, tokens = mask("Wi-Fi 6E, Bluetooth 5.3, USB 3.2 Gen 2, 2.4 GHz/5 GHz, LPDDR5X-7500")
    assert not re.search(r"\d", re.sub(r"⟦\d+⟧", "", template))
    assert "6E" in tokens and "LPDDR5X" in tokens


# ------------------------------------------------------------------ lookup
def test_whole_string_with_new_numbers_uses_the_same_wording():
    assert translate("Nặng 1.36 kg", TABLE) == "Weighs 1.36 kg"
    assert translate("Nặng 2,1 kg", TABLE) == "Weighs 2,1 kg"


def test_a_missing_value_is_translated_piece_by_piece():
    en, complete = translate_full("Sạc nhanh 20W, Định vị GPS | Trung Quốc", TABLE)
    assert en == "Fast charging 20W, GPS positioning | China" and complete


def test_an_untranslatable_piece_is_reported_not_hidden():
    en, complete = translate_full("Định vị GPS, Chống nước", TABLE)
    assert en == "GPS positioning, Chống nước" and not complete
    assert check_string("Định vị GPS, Chống nước", TABLE) == ["not in the table"]


def test_text_without_vietnamese_stays_as_it_is():
    assert translate_full("Snapdragon 8 Gen 3", TABLE) == ("Snapdragon 8 Gen 3", True)
    assert translate(None, TABLE) is None


def test_unaccented_vietnamese_still_needs_translating():
    assert needs_translation("Jack tai nghe 3.5 mm") and needs_translation("Cao 511 mm")
    assert not needs_translation("3-pin Plug") and not needs_translation("PIN Pogo")


def test_a_key_with_the_tgdd_colon_finds_its_entry():
    assert translate("Màn hình rộng:", TABLE) == "Wide screen"


def test_decomposed_accents_are_found():
    import unicodedata
    assert translate(unicodedata.normalize("NFD", "Trung Quốc"), TABLE) == "China"


# ------------------------------------------------------------------ checker
def test_checker_flags_each_kind_of_bad_entry():
    assert check_pair("Nặng ⟦0⟧ kg", "Weighs ⟦0⟧ kg") == []
    assert check_pair("Nặng ⟦0⟧ kg", "Weighs kg")[0].startswith("placeholders")
    assert check_pair("Nặng ⟦0⟧ kg", "Weighs ⟦0⟧ ⟦0⟧ kg")[0].startswith("placeholders")
    assert check_pair("Hai camera", "2 cameras") == ["digits written outside placeholders"]
    assert check_pair("Màn hình", "Màn hình") == ["Vietnamese letters left"]
    assert check_pair("Jack tai nghe", "Jack tai nghe") == ["unaccented Vietnamese word left"]
    assert check_pair("Màn hình", " ") == ["empty"]


def test_numbers_are_compared_as_a_multiset():
    assert numbers("8 GB, 1,36 kg") == numbers("1,36 kg - 8 GB")
    assert check_string("Nặng 1.36 kg", TABLE) == []


def test_tools_check_table_and_strings(tmp_path):
    path = tmp_path / "t.json"
    path.write_text(json.dumps({"version": "x", "entries": {**TABLE, "Dày ⟦0⟧ mm": "Thickness mm"}},
                               ensure_ascii=False), encoding="utf-8")
    report = tools.check_table(path)
    assert list(report["failures"]) == ["Dày ⟦0⟧ mm"] and report["entries"] == len(TABLE) + 1
    strings = ["Trung Quốc", "Chống nước 5 ATM", "Snapdragon 8"]
    out = tools.check_strings(strings, TABLE)
    assert out["need_translation"] == 2 and list(out["failures"]) == ["Chống nước 5 ATM"]
    assert tools.missing_templates(strings, TABLE) == ["Chống nước ⟦0⟧ ATM"]


# ------------------------------------------------------------------ the committed table
def test_the_committed_table_passes_its_checker():
    report = tools.check_table(TABLE_PATH)
    assert report["entries"] > 3000 and report["failures"] == {}


def test_the_committed_table_translates_real_rows():
    table = load_table()
    for vi in ["Màn hình", "Kích thước màn hình", "Sản xuất tại", "Trung Quốc", "Jack tai nghe 3.5 mm"]:
        en, complete = translate_full(vi, table)
        assert complete and not needs_translation(en) and numbers(en) == numbers(vi), vi


# ------------------------------------------------------------------ the API answer
ROWS = [
    {"group_name": "Màn hình", "spec_key": "Kích thước màn hình", "spec_value": "14 inch", "source_url": "u", "scraped_at": None},
    {"group_name": "Bộ nhớ RAM, Ổ cứng", "spec_key": "RAM", "spec_value": "8 GB", "source_url": "u", "scraped_at": None},
    {"group_name": None, "spec_key": "Sản xuất tại", "spec_value": "Trung Quốc", "source_url": "u", "scraped_at": None},
]
PRODUCT = {"id": 1, "name": "Laptop X", "display_name": "X", "product_url": None, "category": "laptops"}


def test_english_answer_keeps_numbers_and_parts_from_the_vietnamese(monkeypatch):
    import spec_api
    monkeypatch.setattr(spec_api, "translate", lambda text: translate(text, TABLE))
    vi = build(PRODUCT, ROWS)
    en = build(PRODUCT, ROWS, "en")
    assert vi["lang"] == "vi" and en["lang"] == "en"
    assert [p["part"] for p in en["parts"]] == [p["part"] for p in vi["parts"]]
    assert en["normalized"]["screen_inch"]["value"] == vi["normalized"]["screen_inch"]["value"] == 14
    assert en["normalized"]["ram_gb"]["value"] == 8
    assert en["normalized"]["origin"]["value"] == "China" and vi["normalized"]["origin"]["value"] == "Trung Quốc"
    assert en["specs"][0] == {"group": "Screen", "key": "Screen size", "value": "14 inch"}
    assert en["parts"][0]["rows"][0]["key"] == "Screen size"
    assert vi["specs"][0]["key"] == "Kích thước màn hình"


def test_an_unknown_language_answers_in_vietnamese():
    assert build(PRODUCT, ROWS, "xx")["lang"] == "vi"
