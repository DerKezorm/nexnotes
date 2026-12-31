"""The words of the bell (U3) in the operator's language: one notice per new version. ``{app}`` the app's name,
``{version}`` the version without ``v``. Ortsangaben with „›“ (E46)."""

from __future__ import annotations

from .config import current

WORDS: dict[str, dict[str, str]] = {
    "de": {
        "title": "{app} {version} ist erschienen",
        "text": "Was neu ist, steht unter Einstellungen › Über {app}.",
    },
    "en": {
        "title": "{app} {version} is out",
        "text": "What is new is under Settings › About {app}.",
    },
    "fr": {
        "title": "{app} {version} est disponible",
        "text": "Les nouveautés sont sous Réglages › À propos de {app}.",
    },
    # Since 0.2.0: only for an app that names it in ``AppConfig.languages``.
    "es": {
        "title": "Ya está disponible {app} {version}",
        "text": "Las novedades están en Ajustes › Acerca de {app}.",
    },
}


def notice(language: str | None, version: str) -> dict[str, str]:
    """Title and text of the bell's notice about ``version`` in ``language``, one of ``AppConfig.languages``, else in
    English."""
    base = (language or "").lower().split("-")[0]
    words = WORDS[base] if base in WORDS and base in current().languages else WORDS["en"]
    values = {"app": current().app_name, "version": version.strip().removeprefix("v")}
    return {key: text.format(**values) for key, text in words.items()}
