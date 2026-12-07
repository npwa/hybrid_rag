"""Layout-preserving OCR (HYR-17).

The first version joined every recognised word with a space, which threw away what Tesseract knows about lines and columns, and ran on
small screenshots at their native size, where decimal points disappear. This module keeps the structure instead:

- small images are enlarged before recognition (a screenshot's 11 px digits lose their decimal points otherwise);
- words are regrouped into lines using Tesseract's own block/paragraph/line numbers, one output line per recognised line;
- inside a line, a gap wider than the text height becomes a TAB, so a table row comes out as tab-separated cells;
- a blank line separates Tesseract blocks (paragraphs);
- mode "auto" (default): page mode 3 (Tesseract's automatic segmentation) first; if the page is full of numbers, page mode 6 (one uniform
  block, which keeps table rows on one line) is tried too and wins only if it recovers clearly more table rows without a clearly lower confidence. Prose keeps mode 3.

Plain text pages come out as before, with line breaks added; tables come out as TSV-like rows.
"""
from __future__ import annotations

import math
from statistics import median

import pytesseract
from PIL import Image, ImageOps

from ingest.config import Config

TAB_GAP_FACTOR = 1.2          # a gap wider than this many text heights starts a new cell
MAX_PIXELS = 30_000_000       # never enlarge past this many pixels (memory and time)
AUTO_MIN_NUMBERS = 8          # "auto": try the table mode only when the page has at least this many numeric tokens
AUTO_MIN_ROWS = 3             # ... and it must give at least this many rows with 3+ tab-separated gaps,
AUTO_ROW_GAIN = 1.5           # ... and this many times the rows the automatic mode gave,
AUTO_MAX_CONF_DROP = 10.0     # ... and its mean confidence must not be more than this many points below mode 3's (garbage can look tabular)


def preprocess(img: Image.Image) -> Image.Image:
    return ImageOps.autocontrast(ImageOps.grayscale(img))


def upscale_factor(width: int, height: int, target_width: int, max_factor: int) -> int:
    """Whole-number enlargement so that the image is about `target_width` wide; 1 when it is already large."""
    if width <= 0 or width >= target_width:
        return 1
    factor = min(max_factor, math.ceil(target_width / width))
    while factor > 1 and width * height * factor * factor > MAX_PIXELS:
        factor -= 1
    return factor


def layout_text(data: dict) -> str:
    """Turn pytesseract's image_to_data dictionary into text: lines, tabs between columns, a blank line between blocks."""
    lines: dict[tuple[int, int, int], list[tuple[int, int, int, str]]] = {}
    for i, raw in enumerate(data["text"]):
        word = raw.strip()
        if not word or float(data["conf"][i]) < 0:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        left = int(data["left"][i])
        lines.setdefault(key, []).append((left, left + int(data["width"][i]), int(data["height"][i]), word))

    out: list[str] = []
    last_block = None
    for (block, _par, _line), words in lines.items():
        words.sort()
        height = median(w[2] for w in words) or 1
        text = words[0][3]
        for prev, cur in zip(words, words[1:]):
            text += ("\t" if cur[0] - prev[1] > TAB_GAP_FACTOR * height else " ") + cur[3]
        if last_block is not None and block != last_block:
            out.append("")
        out.append(text)
        last_block = block
    return "\n".join(out)


def confidences(data: dict) -> list[float]:
    return [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]


def table_rows(text: str) -> int:
    """Lines that look like table rows: at least four cells separated by tabs."""
    return sum(1 for line in text.splitlines() if line.count("\t") >= 3)


def numeric_tokens(text: str) -> int:
    return sum(1 for token in text.split() if any(ch.isdigit() for ch in token))


def _recognise(gray: Image.Image, config: Config, psm: int) -> tuple[str, list[float]]:
    data = pytesseract.image_to_data(
        gray, lang=config.tesseract_lang, config=f"--psm {psm} -c preserve_interword_spaces=1",
        output_type=pytesseract.Output.DICT,
    )
    return layout_text(data), confidences(data)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _attempt(gray: Image.Image, config: Config, mode: str) -> tuple[str, list[float]]:
    if mode != "auto":
        return _recognise(gray, config, int(mode))
    text, confs = _recognise(gray, config, 3)
    if numeric_tokens(text) < AUTO_MIN_NUMBERS:
        return text, confs
    text6, confs6 = _recognise(gray, config, 6)
    rows, rows6 = table_rows(text), table_rows(text6)
    good = getattr(config, "ocr_confidence_high", 70.0)
    # structure may cost a little confidence, but never turns a below-threshold read into a worse one
    if (rows6 >= AUTO_MIN_ROWS and rows6 >= AUTO_ROW_GAIN * rows and _mean(confs6) >= _mean(confs) - AUTO_MAX_CONF_DROP
            and (_mean(confs6) >= good or _mean(confs6) >= _mean(confs))):
        return text6, confs6
    return text, confs


def ocr_image(img: Image.Image, config: Config, *, psm: int | str | None = None, prep: bool = True) -> tuple[str, list[float]]:
    """OCR one image (already opened). Returns (text with layout, per-word confidences). `psm`: 3, 6 or "auto"; default from the config.
    `prep`: grayscale + auto-contrast first (images, as before); scanned PDF pages are passed on unchanged, as before, because converting
    them can make coloured text vanish. When the enlarged image reads with low confidence (icons and thin strips sometimes read worse
    when enlarged), the original size is read too and the better result is kept."""
    gray = preprocess(img) if prep else img
    mode = str(config.ocr_psm if psm is None else psm)
    factor = upscale_factor(gray.width, gray.height, config.ocr_upscale_target_width, config.ocr_upscale_max)
    if factor == 1:
        return _attempt(gray, config, mode)
    text, confs = _attempt(gray.resize((gray.width * factor, gray.height * factor), Image.LANCZOS), config, mode)
    if _mean(confs) >= getattr(config, "ocr_confidence_high", 70.0):
        return text, confs
    text1, confs1 = _attempt(gray, config, mode)
    return (text1, confs1) if _mean(confs1) > _mean(confs) else (text, confs)
