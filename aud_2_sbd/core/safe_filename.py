"""File names that open on every system: letters of any language, digits, spaces and . _ - are kept.

Slashes become dashes (a "5/4" stays readable), & becomes "and", accents and scripts are left as they
are, everything else goes. The title tag keeps the title as it was typed.
"""
import unicodedata

KEEP = " ._-"
MAPPED = {"/": "-", "\\": "-", "&": " and ", "–": "-", "—": "-", "+": " and ", "=": "-", ";": ",", "’": "", "'": ""}


def clean(name, fallback="Untitled", max_length=120):
    text = unicodedata.normalize("NFC", str(name))
    text = "".join(MAPPED.get(c, c) for c in text)
    text = "".join(c for c in text if c in KEEP or unicodedata.category(c)[0] in "LNM")
    text = " ".join(text.split()).strip(" .")
    return text[:max_length].rstrip(" .") or fallback
