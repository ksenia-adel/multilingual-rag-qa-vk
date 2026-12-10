"""Course identity, independent of the language of a question or document.

Names come from the three translated internship guides in the prepared corpus.
This is a small explicit catalogue, not automatic translation or fuzzy matching.
"""
import re


COURSE_ALIASES = {
    "NTR0520": ("Erialapraktika I", "Professional Internship I", "Профессиональная практика I",
                "Профессиональной практики I", "Профессиональной практике I"),
    "NTR0530": ("Erialapraktika II", "Professional Internship II", "Профессиональная практика II",
                "Профессиональной практики II", "Профессиональной практике II"),
    "NTR0540": ("Töökeskkonna praktika", "Work Environment Internship", "Практика в рабочей среде",
                "Практики в рабочей среде", "Практике в рабочей среде"),
}
COURSE_SEARCH_VERSION = "course-aware-v2"
# Spaced/hyphenated codes require a known course prefix: ordinary text such as
# "in 2027", "year 2027" or "EAP 200" must not become a course filter.
_PREFIXES = '|'.join(sorted({re.match(r'[A-Z]+', code).group() for code in COURSE_ALIASES}))
CODE_PATTERN = re.compile(
    rf"(?<!\w)([a-z]{{2,6}}\d{{3,6}}|(?:{_PREFIXES})[ -]\d{{3,6}})(?!\w)", re.I)


def explicit_course_codes(text: str) -> list[str]:
    return list(dict.fromkeys(re.sub(r'[ -]', '', match).upper() for match in CODE_PATTERN.findall(text)))


def resolve_course_codes(text: str) -> list[str]:
    codes = explicit_course_codes(text)
    if codes:
        return codes  # An explicit code takes precedence over a translated name.
    normalized = " ".join(text.casefold().split())
    return [code for code, aliases in COURSE_ALIASES.items()
            if any(re.search(r"(?<!\w)" + re.escape(alias.casefold()) + r"(?!\w)", normalized)
                   for alias in aliases)]


def document_course_code(title: str, first_text: str = "") -> str | None:
    """Only an unambiguous title/header identifies a whole course document.

Do not tag general regulations merely because they mention a course in the body.
"""
    codes = resolve_course_codes(title)
    if len(codes) == 1:
        return codes[0]
    if codes:
        return None
    header = first_text[:250]
    codes = explicit_course_codes(header)
    names = resolve_course_codes(CODE_PATTERN.sub(" ", header))
    return codes[0] if len(codes) == 1 and names == codes else None
