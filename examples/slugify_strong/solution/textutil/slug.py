import re
import unicodedata


def slugify(text):
    """Lowercase ASCII slug: accents removed, runs of other characters become one dash."""
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower())
    return slug.strip("-")
