def detect_language(text: str) -> str:
    if any("а" <= char.lower() <= "я" or char.lower() == "ё" for char in text):
        return "ru"
    try:
        from langdetect import detect

        detected = detect(text)
        return detected if detected in {"et", "ru", "en"} else "en"
    except Exception:
        return "en"


def not_found_message(language: str) -> str:
    messages = {
        "et": "Vastust ei leitud teadmistebaasist.",
        "ru": "Ответ не найден в базе знаний.",
        "en": "The answer was not found in the knowledge base.",
    }
    return messages.get(language, messages["en"])


def response_language(text: str, ignored_names=()) -> str | None:
    """Conservative output check; names/codes and short numeric answers are not prose."""
    import re
    for name in sorted(set(ignored_names), key=len, reverse=True):
        if name:
            text = re.sub(re.escape(name), ' ', text, flags=re.I)
    text = re.sub(r'https?://\S+|\b[A-Z]{2,6}\d{3,6}\b', ' ', text, flags=re.I)
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 20:
        return None
    cyrillic = sum('а' <= c.casefold() <= 'я' or c.casefold() == 'ё' for c in letters)
    if cyrillic / len(letters) > .6:
        return 'ru'
    if len(re.findall(r'[^\W\d_]+', text)) < 5:
        return None
    try:
        from langdetect import DetectorFactory, detect_langs
        DetectorFactory.seed = 0
        candidates = detect_langs(text)
        best = candidates[0]
        return best.lang if best.prob >= .9 and best.lang in {'et', 'en', 'ru'} else None
    except Exception:
        return None


def language_error_message(language: str) -> str:
    return {
        'et': 'Vastuse koostamine eesti keeles ebaõnnestus. Palun proovige uuesti.',
        'en': 'The model could not produce an answer in English. Please try again.',
        'ru': 'Не удалось сформировать ответ на русском языке. Пожалуйста, повторите вопрос.',
    }.get(language, 'Could not produce an answer in the requested language. Please try again.')
