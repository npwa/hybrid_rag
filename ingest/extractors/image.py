"""png/jpg/jpeg/bmp/gif OCR extraction — §6. Layout (lines, tab-separated columns, enlargement of small images): ocr_layout.py (HYR-17)."""
from __future__ import annotations

from pathlib import Path

from PIL import Image

from ingest.config import Config
from ingest.extractors import ExtractionResult
from ingest.extractors.ocr_layout import ocr_image


def extract_image(path: Path, config: Config) -> ExtractionResult:
    try:
        img = Image.open(path)
        img.load()
    except Exception as e:
        return ExtractionResult(status="failed", error_message=f"could not open image: {e}")

    try:
        text, confs = ocr_image(img, config)
    except Exception as e:
        return ExtractionResult(status="failed", error_message=f"OCR failed: {e}")

    avg_conf = sum(confs) / len(confs) if confs else 0.0

    if not text.strip():
        return ExtractionResult(
            status="failed", ocr_used=True, ocr_confidence=avg_conf,
            error_message="OCR produced no text",
        )

    if avg_conf >= config.ocr_confidence_high:
        return ExtractionResult(status="ocr_extracted", text=text, ocr_used=True, ocr_confidence=avg_conf)

    if avg_conf >= config.ocr_confidence_low:
        return ExtractionResult(status="ocr_low_confidence", text=text, ocr_used=True, ocr_confidence=avg_conf)

    return ExtractionResult(
        status="failed", ocr_used=True, ocr_confidence=avg_conf,
        error_message=f"OCR confidence {avg_conf:.1f} below failure threshold {config.ocr_confidence_low}",
    )
