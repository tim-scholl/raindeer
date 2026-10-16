"""The text layer of a PDF, page by page, as intake's parser reads it (task 3.7)."""

from raindeer.intake.parsing import parse


def page_texts(pdf: bytes) -> list[str]:
    """One string per page; empty for a page without a text layer (a scan)."""
    return [page.text for page in parse(pdf, "application/pdf").pages]
