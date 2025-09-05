# utils/image_utils.py
import fitz  # PyMuPDF
import pytesseract
from PIL import Image
import io
from typing import List

def pdf_to_images(pdf_path: str, dpi: int = 300) -> List[Image.Image]:
    """Convert each page of a PDF to a PIL image."""
    images = []
    with fitz.open(pdf_path) as pdf:
        for page_num in range(len(pdf)):
            page = pdf[page_num]
            try:
                pix = page.get_pixmap(dpi=dpi)  # type: ignore[attr-defined]
            except AttributeError:
                pix = page.getPixmap(dpi=dpi)  # type: ignore[attr-defined]
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            images.append(img)
    return images

def ocr_images(images: List[Image.Image]) -> str:
    """Run OCR on a list of PIL images and return combined text."""
    return "\n".join(pytesseract.image_to_string(img) for img in images)
