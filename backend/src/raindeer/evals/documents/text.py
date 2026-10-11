"""The text layer of a PDF, page by page (pypdfium2, as intake's parser in task 3.7)."""

import pypdfium2


def page_texts(pdf: bytes) -> list[str]:
    """One string per page; empty for a page without a text layer (a scan)."""
    document = pypdfium2.PdfDocument(pdf)
    try:
        texts: list[str] = []
        for index in range(len(document)):
            page = document[index]
            textpage = page.get_textpage()
            texts.append(str(textpage.get_text_range()))
            textpage.close()
            page.close()
        return texts
    finally:
        document.close()
