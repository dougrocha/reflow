"""Conservative checks for OCR text used as navigation or a document title."""

import re


def ocr_noise_reason(text: str, unicode_errors: int = 0) -> str | None:
    """Explain visible OCR corruption without guessing corrections or requiring a dictionary.

    These checks apply only to OCR. Suspect text can still be read as a paragraph, but
    its font size is insufficient evidence for promoting it to document navigation.
    """
    if unicode_errors:
        return "unmapped characters in OCR text"
    chars = [ch for ch in text if not ch.isspace() and ch not in "()[]-–—.,:;'’\"/&"]
    if not chars or sum(ch.isalpha() for ch in chars) / len(chars) < 0.6:
        return "low letter share in OCR text"
    if re.search(r"\d+[^\W\d_]{3,}|[^\W\d_]{3,}\d+[^\W\d_]", text):
        return "digits inside OCR words"
    for word in re.findall(r"[^\W\d_]+", text):
        if (word.lower() != word.upper()
                and not (word.islower() or word.isupper() or word.istitle())):
            return "implausible capitalization in OCR words"
    return None
