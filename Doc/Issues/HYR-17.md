# HYR-17: OCR flattens tables (no lines or columns) and loses decimal points in small screenshots

- **Severity:** Medium (financial tables in screenshots became unusable text; no data loss)
- **Status:** Fixed in code 2026-11-22 (step 1: layout-preserving Tesseract); the existing OCR'd files still need `run_ingest.py --reocr`, and the remaining digit errors are open (steps 2 and 3 below)
- **Component:** `ingest/extractors/ocr_layout.py` (new), `image.py`, `pdf.py`, `ingest/pipeline.py`, `ingest/config.py`

## Impact
About 1,200 files went through OCR (images 487 png, 346 jpg, 190 gif; 159 PDFs). Table screenshots, for example a brokerage positions page, came out as one line of
words: no row breaks, column values collected at the end, and decimal points missing from amounts (`$23715678` for `$237,156.78`). Questions about such documents
cannot be answered from the text.

## Description
Two causes, both in our code and not in Tesseract itself:
1. `extract_image` and `_ocr_pdf` asked Tesseract for each word's position and line, then discarded it with `" ".join(words)`.
2. Small images (a screenshot is about 1,080 px wide, with 11 px digits) were recognised at their native size, where decimal points vanish.

## Fix (step 1, done)
- New `ocr_layout.ocr_image`: enlarge images narrower than 2,400 px by a whole factor (at most 3x, 30 MP cap); regroup words into lines by Tesseract's block/paragraph/line
  numbers; a gap wider than 1.2 text heights becomes a TAB; a blank line between blocks. Used by both the image and the PDF OCR paths.
- `ocr_psm: auto` (default): page mode 3 first; when the page has at least 8 numeric tokens, mode 6 (uniform block, keeps rows together) is also run and wins only if it gives
  at least 3 table rows and 1.5 times mode 3's, its confidence is within 10 points of mode 3's, and it does not turn a below-threshold read into a worse one. Prose pages stay on mode 3.
- Safeguards found by testing on real files: when the enlarged image reads below the "high" confidence threshold, the original size is read too and the better result is kept
  (icons and thin strips read worse when enlarged); scanned PDF pages are passed to OCR unchanged, as before (grayscale conversion made coloured text vanish on one). `ocr_psm: 3|6` fixes it; keys `ocr_psm`, `ocr_upscale_target_width`, `ocr_upscale_max` are optional.
- `run_ingest.py --reocr`: extract again every file that went through OCR (successful or failed), even when unchanged, because unchanged files are otherwise reused.
- Tests: `tests/test_ocr_layout.py` (layout, tabs, blocks, upscale factors, auto mode, `--reocr` reuse rule, config defaults, a rendered small table).

Measured on the seven brokerage screenshots in the test set: mean confidence 54-84 before (mostly 54-69), 82-85 after; numbers with decimals found 22 to 60 in one example; table rows
(4+ cells) 0 to 31 per page depending on the screenshot, where mode 3 alone gave 0 to 15.

## Not fixed (open)
- Single digits are still misread on bold or tiny text (`21:13` for `21.13`, `9682` for `96.82`, `267%` for `2.67%`, `-014%`). Remedies in order: (2) compare Docling and
  img2table with Tesseract on 15 to 20 real screenshots against hand-checked values; (3) a local vision model (Ollama) as a fallback for table-like images, with a sum check
  (row values must add up to the Total row) to catch invented digits.
- A 1,500-character chunk can split a table and lose its header row. Repeat the header in each chunk, or write each row as "Symbol MMCA, Last price 21.13, ...".
- Regression check: 80 randomly chosen files that had been OCR'd (28 PDFs, 52 images) were run through the new code and compared with the stored confidence: none got worse by more than 10 points or newly failed
  (the first version had 5 and 1 such cases; they led to the two safeguards above). That compares confidence, not correctness: no PDF was checked against ground truth.

## Applying it to the existing files
Nothing was re-extracted yet (the manifest and index are unchanged). To do it, when no maintenance run is active: `.venv/bin/python run_ingest.py --reocr`, then the usual
chunk and index steps (`./run_maintenance.sh`). Expect OCR of about 1,200 files across all cores (roughly 1 s per screenshot, longer for multi-page PDFs); the console's
Index health page and the failed-files report show the result. Compare a few files before and after (`extracted_text/...png.txt`).

## Acceptance
- After `--reocr` and a re-index, `extracted_text/Finance/Holdings/Screenshot at 2026-11-21 22-56-25.png.txt` has one line per table row with tab-separated cells and amounts with decimal points.
- Question "what is the value of the VTEC position" answers from that file with a figure that matches the screenshot (116,184.00).
- No regression in `scripts/run_gold_set.py` and no rise in `failed` OCR files (488 now).
- Steps 2 and 3 decided (do or drop), digit errors counted on the sample.

## Related
HYR-06 (low-confidence OCR coverage), `ingest/extractors/image.py`, `Doc/step-1-requirements.md` (§6 OCR).
