"""PDF text extraction using pypdf."""

from pathlib import Path

from pypdf import PdfReader


class PDFExtractionError(Exception):
    """Raised when a PDF cannot be read or contains no extractable text."""


def extract_pages_from_pdf(file_path: Path) -> list[str]:
    """Extract text from each page of a PDF file.

    Returns a list of strings (one entry per page, in order).
    Raises PDFExtractionError if the file is invalid or has no extractable text.
    """
    try:
        reader = PdfReader(str(file_path))
    except Exception as exc:
        raise PDFExtractionError(f"Could not read PDF file: {exc}") from exc

    if len(reader.pages) == 0:
        raise PDFExtractionError("PDF contains zero pages.")

    pages: list[str] = []
    for page in reader.pages:
        # extract_text() can return None on image-only pages
        page_text = page.extract_text() or ""
        pages.append(page_text)

    # Reject scanned/image-only PDFs where every page is empty
    if not any(page.strip() for page in pages):
        raise PDFExtractionError(
            "PDF contains no extractable text (it may be a scanned image)."
        )

    return pages
