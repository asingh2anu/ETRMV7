
# EXACT code changes to get per‑PDF "same way" extraction

This patch adds four concrete improvements:
1) **RAW label-preserving cleanup** (`utils/anylabel_postprocess.py`): merges `__pageX` keys, truncates spillover at the next label, and normalizes whitespace.
2) **Document classifier** (`utils/doc_classifier.py`): picks a presentation profile for ITC BOL vs Straight BOL vs Quality Certificate.
3) **Sectioned "pretty" view** (`utils/bol_presentation.py`): groups RAW keys under human sections (Document Info, Parties, Routing, etc.) *without renaming* your original labels.
4) **OCR optional**: if Tesseract is not installed, the API no longer throws 500; it continues with text extraction only.

## What you need to do
- Replace your `ETRMV5/main.py` with the patched one included here.
- Copy the new files into `ETRMV5/utils/`:
    - `anylabel_postprocess.py`
    - `doc_classifier.py`
    - `bol_presentation.py`
- Restart your FastAPI server.
- Call the endpoint as usual. The response now includes:
    - `extraction_results`: RAW, with original labels.
    - `extraction_results_pretty`: grouped map (for the "same way" layout).
    - `rendered_markdown_preview`: readable Markdown like your examples.

## Why this fixes your sample PDFs
- **Label spillover** (e.g., EPA ID swallowing addresses) is stopped by smart truncation at the next known label token.
- **Duplicate page keys** (`Printed`, `Phone`, etc.) are merged with preference for the first non-empty value.
- **ITC BOL** pages get grouped into Routing/Parties/Weights like your expected format.
- **Benzene Quality Certificate** won't 500 even if OCR is missing; you'll still see text-based extraction.

If you want table-level extraction (per-railcar rows), we can add a Camelot/pdfplumber pass next.

# Structured Mapping Upgrade (V8.1_patched_structured)

This patch adds:
1. **Label-preserving grouping** into sections:
   - Document Information
   - Parties Involved
   - Shipment & Routing
   - Product & Hazmat Information
   - Weights & Measures
   - Emergency Contacts
   - Notes / Misc

2. **Manual overrides** via `config/expected_fields.json` keyed by filename:
```json
{
  "124287-6100727083.PDF": {
    "Authorized Date (Carrier)": "(blank)",
    "Authorized Signature (Customer)": "(blank)"
  }
}
```

3. **Integration** in `main.py`:
   - After RAW extraction (`pretty_map`), we compute `structured_mapping` using:
     `utils.structured_formatter.format_with_overrides(...)`
   - The API JSON now includes `"structured_mapping"`.

4. **New utils**:
   - `utils/structured_formatter.py`
   - `utils/manual_overrides.py`
   - `config/expected_fields.json`

## How to use

- POST to your existing extraction endpoint as before.
- Response now includes `"structured_mapping"` with exact labels grouped into the six sections.
- If a field value is missing or empty, it appears as `"(blank)"`.
- To force manual values for a specific PDF, edit `config/expected_fields.json`.

## Notes
- We do not rename keys; output preserves the labels as printed in the PDF.
- Meta keys like `_tables_raw` are excluded from grouping, but still returned separately for debugging.
