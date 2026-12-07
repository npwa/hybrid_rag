"""HYR-17: OCR keeps lines and table columns (tab-separated) and enlarges small images so decimal points survive."""
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from PIL import Image, ImageDraw, ImageFont

from ingest.config import Config
from ingest.extractors.image import extract_image
from ingest.extractors import ocr_layout
from ingest.extractors.ocr_layout import layout_text, ocr_image, upscale_factor
from ingest.pipeline import _can_reuse
from tests.conftest import ROOT


def word(text, left, width, height=10, block=1, par=1, line=1, conf=90):
    return dict(text=text, left=left, width=width, height=height, block_num=block, par_num=par, line_num=line, conf=conf)


def data(*words):
    return {k: [w[k] for w in words] for k in words[0]}


def test_layout_text_lines_tabs_and_blocks():
    d = data(
        word("Price", 0, 40), word("Paid", 45, 30), word("Value", 200, 40),                  # a wide gap -> tab, a narrow gap -> space
        word("Total", 0, 40, line=2), word("1,375.07", 200, 60, line=2),
        word("Footer", 0, 50, block=2),                                                        # new block -> blank line
        word("noise", 0, 10, block=2, line=2, conf=-1), word("   ", 20, 5, block=2, line=2),   # skipped: no confidence / blank
    )
    assert layout_text(d) == "Price Paid\tValue\nTotal\t1,375.07\n\nFooter"


@pytest.mark.parametrize("width,height,expected", [(1082, 607, 3), (1500, 800, 2), (2400, 1000, 1), (3000, 2000, 1), (0, 10, 1)])
def test_upscale_factor(width, height, expected):
    assert upscale_factor(width, height, 2400, 3) == expected


def test_upscale_factor_respects_the_pixel_cap():
    assert upscale_factor(2000, 2500, 2400, 3) == 2      # 2x = 20 MP
    assert upscale_factor(1000, 4000, 2400, 3) == 2      # 3x would be 36 MP, over the 30 MP cap


def test_can_reuse_reocr_rereads_ocr_files_only():
    row = lambda status, ocr: {"content_hash": "h", "status": status, "ocr_used": ocr}
    assert _can_reuse(row("ocr_extracted", 1), "h", "include") is True                      # normal runs keep the stored OCR text
    assert _can_reuse(row("ocr_extracted", 1), "h", "include", reocr=True) is False
    assert _can_reuse(row("failed", 1), "h", "include", reocr=True) is False                 # OCR failures are tried again too
    assert _can_reuse(row("extracted", 0), "h", "include", reocr=True) is True               # text files are untouched


def test_old_config_without_ocr_keys_gets_defaults(tmp_path):
    raw = yaml.safe_load((ROOT / "config" / "ingest_config.example.yaml").read_text())
    for k in ("ocr_psm", "ocr_upscale_target_width", "ocr_upscale_max"):
        raw.pop(k, None)
    raw["working_dir"] = str(tmp_path); raw["source_root"] = str(tmp_path)
    p = tmp_path / "c.yaml"; p.write_text(yaml.safe_dump(raw))
    c = Config.load(p)
    assert (c.ocr_psm, c.ocr_upscale_target_width, c.ocr_upscale_max, c.reocr) == ("auto", 2400, 3, False)


FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


@pytest.mark.skipif(not shutil.which("tesseract") or not FONT.exists(), reason="needs tesseract and DejaVu Sans")
def test_small_table_screenshot_keeps_decimals_and_columns(tmp_path):
    """A small (11 px) table image: before HYR-17 this came out as one line of words, with no row or column structure."""
    rows = [("Symbol", "Qty", "Price Paid", "Value"), ("AAA", "2500", "20.58", "52,825.00"), ("BBB", "1200", "98.16", "116,184.00"),
            ("Total", "", "169,243.93", "237,156.78")]
    img = Image.new("RGB", (560, 110), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(FONT), 11)
    for r, row in enumerate(rows):
        for x, cell in zip((10, 150, 260, 430), row):
            d.text((x, 10 + r * 24), cell, fill="black", font=font)
    path = tmp_path / "table.png"; img.save(path)

    raw = yaml.safe_load((ROOT / "config" / "ingest_config.example.yaml").read_text())
    raw["working_dir"] = str(tmp_path); raw["source_root"] = str(tmp_path)
    (tmp_path / "c.yaml").write_text(yaml.safe_dump(raw))
    res = extract_image(path, Config.load(tmp_path / "c.yaml"))

    lines = res.text.splitlines()
    assert len(lines) == 4
    assert lines[1].split("\t") == ["AAA", "2500", "20.58", "52,825.00"]
    assert lines[3].split("\t")[-2:] == ["169,243.93", "237,156.78"]


def test_auto_mode_picks_the_table_mode_only_for_number_heavy_pages(monkeypatch):
    cfg = SimpleNamespace(ocr_psm="auto", ocr_upscale_target_width=2400, ocr_upscale_max=3, tesseract_lang="eng")
    row = "A\t1.00\t2.00\t3.00\t4.00"
    fragmented = "A 1.00\nB 2.00\nC 3.00\nD 4.00\nE 5.00 6.00 7.00 8.00 9.00"      # mode 3 split the columns apart
    table = "\n".join([row] * 5)
    calls = []

    def fake(gray, config, psm):
        calls.append(psm)
        return (fragmented if psm == 3 else table), [90.0]
    monkeypatch.setattr(ocr_layout, "_recognise", fake)
    img = Image.new("RGB", (3000, 100), "white")
    assert ocr_image(img, cfg)[0] == table and calls == [3, 6]

    calls.clear()                                                  # prose: only mode 3 runs
    monkeypatch.setattr(ocr_layout, "_recognise", lambda g, c, p: (calls.append(p) or "just some words here", [90.0]))
    assert ocr_image(img, cfg)[0] == "just some words here" and calls == [3]

    calls.clear()                                                  # mode 6 looks tabular but its confidence is far lower: garbage, rejected
    monkeypatch.setattr(ocr_layout, "_recognise", lambda g, c, p: ((fragmented, [90.0]) if p == 3 else (table, [40.0])))
    assert ocr_image(img, cfg)[0] == fragmented

    monkeypatch.setattr(ocr_layout, "_recognise", lambda g, c, p: ((fragmented, [47.0]) if p == 3 else (table, [40.0])))
    assert ocr_image(img, cfg)[0] == fragmented                    # a poor scan (below the threshold) is not made worse for the sake of rows
    monkeypatch.setattr(ocr_layout, "_recognise", lambda g, c, p: ((fragmented, [90.0]) if p == 3 else (table, [82.0])))
    assert ocr_image(img, cfg)[0] == table                         # a good page may lose a few points for structure

    calls.clear()                                                  # a fixed mode is honoured
    monkeypatch.setattr(ocr_layout, "_recognise", lambda g, c, p: (calls.append(p) or "just some words here", [90.0]))
    assert ocr_image(img, cfg, psm=6)[0] == "just some words here" and calls == [6]


def test_bad_psm_in_config_is_rejected(tmp_path):
    raw = yaml.safe_load((ROOT / "config" / "ingest_config.example.yaml").read_text())
    raw.update(working_dir=str(tmp_path), source_root=str(tmp_path), ocr_psm="sideways")
    p = tmp_path / "c.yaml"; p.write_text(yaml.safe_dump(raw))
    with pytest.raises(ValueError):
        Config.load(p)


def test_low_confidence_after_enlarging_falls_back_to_the_original_size(monkeypatch):
    cfg = SimpleNamespace(ocr_psm="3", ocr_upscale_target_width=2400, ocr_upscale_max=3, tesseract_lang="eng", ocr_confidence_high=70.0)
    sizes = []

    def fake(gray, config, psm):
        sizes.append(gray.width)
        return ("Contents", [87.0]) if gray.width == 60 else ("noise words", [50.0])      # the enlarged copy reads worse
    monkeypatch.setattr(ocr_layout, "_recognise", fake)
    assert ocr_image(Image.new("RGB", (60, 60), "white"), cfg)[0] == "Contents" and sizes == [180, 60]

    sizes.clear()                                                                          # a good enlarged read is not repeated
    monkeypatch.setattr(ocr_layout, "_recognise", lambda g, c, p: (sizes.append(g.width) or "fine", [90.0]))
    ocr_image(Image.new("RGB", (60, 60), "white"), cfg)
    assert sizes == [180]
