"""Load and normalize the ingestion config (config/ingest_config.yaml)."""
from __future__ import annotations

import dataclasses
import os
from pathlib import Path

import yaml
from common.instance import resolve_working_dir


def _psm(value) -> str:
    value = str(value).strip().lower()
    if value != "auto" and not value.isdigit():
        raise ValueError(f"ocr_psm must be 'auto' or a Tesseract page mode number, got {value!r}")
    return value


@dataclasses.dataclass
class Config:
    source_root: Path
    working_dir: Path
    extracted_text_dir: Path
    manifest_db: Path
    logs_dir: Path

    exclude_hidden: bool

    include_extensions: set[str]
    exclude_extensions: set[str]
    exclude_suffixes: tuple[str, ...]
    exclude_prefixes: tuple[str, ...]   # e.g. '~$' Office lock files (HYR-04)

    readme_todo_pattern: str
    convert_to_md_script: Path

    pdf_text_min_chars: int

    soffice_binary: str
    soffice_timeout_seconds: int
    empty_conversion_min_chars: int

    ocr_confidence_high: float
    ocr_confidence_low: float
    tesseract_lang: str

    max_workers: int

    # OCR layout (HYR-17); optional in the YAML, these are the defaults
    ocr_psm: str = "auto"               # Tesseract page mode: "auto" (3, plus 6 for number-heavy pages), or 3 / 6 fixed
    ocr_upscale_target_width: int = 2400  # images narrower than this are enlarged (whole-number factor) before OCR
    ocr_upscale_max: int = 3            # largest enlargement factor
    reocr: bool = False                 # run-time only (--reocr): extract OCR'd files again even if unchanged

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))

        working_dir = resolve_working_dir(raw["working_dir"])

        return cls(
            source_root=Path(raw["source_root"]).expanduser(),
            working_dir=working_dir,
            extracted_text_dir=working_dir / raw["extracted_text_dir"],
            manifest_db=working_dir / raw["manifest_db"],
            logs_dir=working_dir / raw["logs_dir"],
            exclude_hidden=bool(raw["exclude_hidden"]),
            include_extensions={e.lower() for e in raw["include_extensions"]},
            exclude_extensions={e.lower() for e in raw["exclude_extensions"]},
            exclude_suffixes=tuple(raw["exclude_suffixes"]),
            exclude_prefixes=tuple(raw.get("exclude_prefixes", ["~$"])),
            readme_todo_pattern=raw["readme_todo_pattern"],
            convert_to_md_script=(working_dir / raw["convert_to_md_script"]),
            pdf_text_min_chars=int(raw["pdf_text_min_chars"]),
            soffice_binary=raw["soffice_binary"],
            soffice_timeout_seconds=int(raw["soffice_timeout_seconds"]),
            empty_conversion_min_chars=int(raw["empty_conversion_min_chars"]),
            ocr_confidence_high=float(raw["ocr_confidence_high"]),
            ocr_confidence_low=float(raw["ocr_confidence_low"]),
            tesseract_lang=raw["tesseract_lang"],
            max_workers=int(raw["max_workers"]) if raw.get("max_workers") else (os.cpu_count() or 4),
            ocr_psm=_psm(raw.get("ocr_psm", "auto")),
            ocr_upscale_target_width=int(raw.get("ocr_upscale_target_width", 2400)),
            ocr_upscale_max=int(raw.get("ocr_upscale_max", 3)),
        )
