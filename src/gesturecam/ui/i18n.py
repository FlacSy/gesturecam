"""Interface language. Strings are written inline as ``t("Русский", "English")`` so they stay next to the code
that shows them; Ukrainian and Polish fall back to English until translations are contributed."""

from __future__ import annotations

LANGUAGES = {"ru": "Русский", "en": "English"}
_current = "ru"


def set_language(lang: str) -> None:
    global _current
    _current = lang if lang in LANGUAGES else "en"


def language() -> str:
    return _current


def t(ru: str, en: str) -> str:
    return ru if _current == "ru" else en
