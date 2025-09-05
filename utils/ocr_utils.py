# utils/ocr_utils.py
from __future__ import annotations

import os
import sys
import shutil
import tempfile
import textwrap
from typing import List, Tuple, Optional, Iterable

from pdf2image import convert_from_path
from PIL import Image, ImageFilter, ImageOps
import pytesseract
import pdfplumber

# ------------------------------------------------------------------ #
# Configuration / Discovery                                          #
# ------------------------------------------------------------------ #

# You can override these via environment variables:
#   POPPLER_PATH  -> directory containing Poppler binaries
#   TESSERACT_CMD -> full path to tesseract executable
#
# Example (Windows):
#   set POPPLER_PATH=C:\tools\poppler-24.08.0\Library\bin
#   set TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe

# Common install hints (used if env vars not set)
COMMON_POPPLER_DIRS = [
    "/usr/bin",
    "/usr/local/bin",
    "/opt/homebrew/bin",  # macOS (brew)
    r"C:\Program Files\poppler-24.08.0\Library\bin",
    r"C:\Program Files\poppler-23.11.0\Library\bin",
    r"C:\tools\poppler\Library\bin",
]

COMMON_TESSERACT_CMDS = [
    "tesseract",  # if in PATH
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def _discover_poppler() -> Optional[str]:
    p = os.environ.get("POPPLER_PATH")
    if p and os.path.exists(p):
        return p
    for cand in COMMON_POPPLER_DIRS:
        if os.path.exists(cand):
            return cand
    return None


def _discover_tesseract() -> Optional[str]:
    cmd = os.environ.get("TESSERACT_CMD")
    if cmd and os.path.exists(cmd):
        pytesseract.pytesseract.tesseract_cmd = cmd
        return cmd
    for cand in COMMON_TESSERACT_CMDS:
        if os.path.exists(cand) or cand == "tesseract":
            # If it's a bare command name, let it resolve via PATH
            pytesseract.pytesseract.tesseract_cmd = cand
            return cand
    return None


# Initialize discovery once
_DISCOVERED_POPPLER = _discover_poppler()
_DISCOVERED_TESSERACT = _discover_tesseract()
if not _DISCOVERED_TESSERACT:
    print("[WARN] Tesseract not discovered; relying on system PATH. Set TESSERACT_CMD if needed.", file=sys.stderr)


# ------------------------------------------------------------------ #
# 1) PDF -> Images                                                   #
# ------------------------------------------------------------------ #

def convert_pdf_to_images(
    pdf_path: str,
    dpi: int = 300,
    poppler_path: Optional[str] = None,
    first_page: Optional[int] = None,
    last_page: Optional[int] = None,
    fmt: str = "png",
) -> Tuple[List[Image.Image], str]:
    """
    Convert PDF pages to images. Returns (images, temp_dir).
    Caller is responsible for removing temp_dir (or use try/finally).
    """
    tmpdir = tempfile.mkdtemp(prefix="pdf_images_")
    pp = poppler_path or _DISCOVERED_POPPLER
    kwargs = {}
    if dpi is not None:
        kwargs["dpi"] = int(dpi)
    if tmpdir is not None:
        kwargs["output_folder"] = tmpdir
    if fmt is not None:
        kwargs["fmt"] = str(fmt)
    if pp is not None:
        kwargs["poppler_path"] = str(pp)
    if first_page is not None:
        kwargs["first_page"] = int(first_page)
    if last_page is not None:
        kwargs["last_page"] = int(last_page)

    images = convert_from_path(pdf_path, **kwargs)
    return images, tmpdir


# ------------------------------------------------------------------ #
# 2) Image preprocessing + OCR                                       #
# ------------------------------------------------------------------ #

def _preprocess(img: Image.Image, binarize: bool = True, sharpen: bool = True) -> Image.Image:
    """
    Light preprocessing for OCR:
      - convert to grayscale
      - optional binarize (fixed threshold)
      - optional sharpen
    """
    g = ImageOps.grayscale(img)
    if binarize:
        # simple threshold (fast & adequate for many scans)
        threshold = 180
        table = [255 if i > threshold else 0 for i in range(256)]
        g = g.point(table)
    if sharpen:
        g = g.filter(ImageFilter.SHARPEN)
    return g


def extract_text_from_images(
    images: Iterable[Image.Image],
    lang: str = "eng",
    psm: Optional[int] = 3,
    oem: Optional[int] = None,
    preprocess: bool = True,
) -> str:
    """
    Extract text from a sequence of images using Tesseract OCR.
    psm:
      3 = Fully automatic page segmentation (default)
      6 = Assume a single uniform block of text
    oem:
      1 = Neural nets LSTM only (modern)
    """
    tess_config_parts = []
    if psm is not None:
        tess_config_parts.append(f"--psm {psm}")
    if oem is not None:
        tess_config_parts.append(f"--oem {oem}")
    tess_config = " ".join(tess_config_parts).strip()

    texts = []
    for img in images:
        im = _preprocess(img) if preprocess else img
        if tess_config:
            txt = pytesseract.image_to_string(im, lang=lang, config=tess_config)
        else:
            txt = pytesseract.image_to_string(im, lang=lang)
        texts.append(txt)
    return "\n".join(texts)


# ------------------------------------------------------------------ #
# 3) Direct text from PDF (no OCR)                                   #
# ------------------------------------------------------------------ #

def extract_text_from_pdf(pdf_path: str) -> str:
    """Extract raw text from PDF using pdfplumber."""
    all_text: List[str] = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                # get_text() is often better at layout; extract_text() is okay too.
                t = page.extract_text() or page.extract_text_simple() or ""
                all_text.append(t)
    except Exception as e:
        print(f"[ERROR] Failed to read PDF with pdfplumber: {e}", file=sys.stderr)
    return "\n".join(all_text)


# ------------------------------------------------------------------ #
# 4) Auto text with OCR fallback + adaptive DPI                      #
# ------------------------------------------------------------------ #

def extract_text_with_fallback(
    pdf_path: str,
    min_text_length: int = 100,
    dpi_trials: Tuple[int, ...] = (200, 300, 400),
    lang: str = "eng",
    psm: Optional[int] = 3,
    oem: Optional[int] = 1,
    preprocess: bool = True,
    page_window: Optional[Tuple[int, int]] = None,  # e.g., (1, 1) for first page only
) -> str:
    """
    Try pdfplumber first; if too short, OCR with adaptive DPI trials.
    Cleans up temporary folders automatically.
    """
    text = extract_text_from_pdf(pdf_path)
    if len(text.strip()) >= min_text_length:
        return text

    print("[INFO] Direct text extraction short; switching to OCR…", file=sys.stderr)

    first_page = last_page = None
    if page_window:
        first_page, last_page = page_window

    for dpi in dpi_trials:
        tmpdir = None
        try:
            images, tmpdir = convert_pdf_to_images(
                pdf_path,
                dpi=dpi,
                poppler_path=_DISCOVERED_POPPLER,
                first_page=first_page,
                last_page=last_page,
            )
            ocr_text = extract_text_from_images(
                images,
                lang=lang,
                psm=psm,
                oem=oem,
                preprocess=preprocess,
            )
            if len(ocr_text.strip()) >= min_text_length or dpi == dpi_trials[-1]:
                return ocr_text
        except Exception as e:
            print(f"[WARN] OCR at {dpi} DPI failed: {e}", file=sys.stderr)
        finally:
            if tmpdir:
                shutil.rmtree(tmpdir, ignore_errors=True)

    # Fallback to whatever we had
    return text


# ------------------------------------------------------------------ #
# CLI for quick debugging                                            #
# ------------------------------------------------------------------ #

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m utils.ocr_utils <pdf_path> [first_page] [last_page]")
        sys.exit(1)

    pdf_file = sys.argv[1]
    first = int(sys.argv[2]) if len(sys.argv) >= 3 else None
    last = int(sys.argv[3]) if len(sys.argv) >= 4 else None

    txt = extract_text_with_fallback(
        pdf_file,
        min_text_length=100,
        dpi_trials=(200, 300, 400),
        lang="eng",
        psm=3,
        oem=1,
        preprocess=True,
        page_window=(first, last) if first and last else None,
    )
    print(textwrap.shorten(txt, width=1000))
