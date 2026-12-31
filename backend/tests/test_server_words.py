"""The words the server says itself (the page of a read link, exports, notifications, requests of AI programs, "(Copy)"
and the like) exist in every language nexnotes ships.

Most of the texts are the page's; these stand in dictionaries by language next to the code that says them, and a new
language forgets them easily: French came with 1.11.0 and they stayed English. The dictionaries are read from the
source, so one that is added later is checked as well.
"""

from __future__ import annotations

import ast
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.models import Account
from app.routers.auth import SHIPPED
from app.services import (
    export,
    history,
    locales,
    mcp,
    note_cards,
    notes,
    notify,
    schluessel_store,
    share_page,
    smart_folders,
)

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "backend" / "app"
FRONTEND = ROOT / "frontend" / "src"
LANGUAGES = tuple(locales.BUILT_IN)
PLACEHOLDER = re.compile(r"\{\{?(\w+)\}?\}")


def dictionaries(source: str) -> list[tuple[int, dict[str, ast.expr]]]:
    """Every dictionary by language in a source: a literal with the keys ``de`` and ``en``."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Dict):
            entries = {key.value: value for key, value in zip(node.keys, node.values, strict=True)
                       if isinstance(key, ast.Constant) and isinstance(key.value, str)}
            if {"de", "en"} <= set(entries):
                found.append((node.lineno, entries))
    return found


def shape(value: ast.expr) -> Any:
    """What has to be the same in every language: the keys, how many texts, and the placeholders of each. ``x_dative``
    is ``x`` in another case, which one language needs and another does not."""
    if isinstance(value, ast.Dict):
        return {key.value: shape(entry) for key, entry in zip(value.keys, value.values, strict=True)
                if isinstance(key, ast.Constant)}
    if isinstance(value, (ast.Tuple, ast.List)):
        return [shape(entry) for entry in value.elts]
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return {name.removesuffix("_dative") for name in PLACEHOLDER.findall(value.value)}
    return None


def problems(source: str, languages: tuple[str, ...] = LANGUAGES) -> list[str]:
    said = []
    for line, entries in dictionaries(source):
        for language in languages:
            if language not in entries:
                said.append(f"{line}: no {language}")
            elif shape(entries[language]) != shape(entries["en"]):
                said.append(f"{line}: {language} differs from en")
    return said


def test_every_dictionary_of_the_server_has_every_shipped_language():
    counted, said = 0, []
    for path in sorted(APP.rglob("*.py")):
        if "vendor" in path.parts:
            continue
        source = path.read_text(encoding="utf-8")
        counted += len(dictionaries(source))
        said += [f"{path.relative_to(APP)}:{entry}" for entry in problems(source)]
    assert said == []
    # The reading finds them: the ones there were on 29.12.2026, and not a handful by accident.
    assert counted >= 18


@pytest.mark.parametrize("source", [
    'A = {"de": "Kopie", "en": "Copy"}',
    'A = {"de": {"a": "x", "b": "y"}, "en": {"a": "x", "b": "y"}, "fr": {"a": "x"}}',
    'A = {"de": "von {name}", "en": "by {name}", "fr": "par {nom}"}',
    'A = {"de": ("a", "{key}"), "en": ("a", "{key}"), "fr": ("a", "")}',
])
def test_the_guard_sees_a_missing_language_a_missing_key_and_another_placeholder(source):
    assert problems(source, ("de", "en", "fr"))


def test_the_lists_of_shipped_languages_agree():
    assert set(SHIPPED) == set(LANGUAGES)
    assert {path.stem for path in (FRONTEND / "i18n").glob("??.json")} == set(LANGUAGES)


# --- The names a smart folder may not take ------------------------------------------------------------------------------


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reserved_names_are_those_the_page_shows(language):
    page = json.loads((FRONTEND / "i18n" / f"{language}.json").read_text(encoding="utf-8"))
    shown = page["smart"]["preset"]
    assert {preset: names[language] for preset, names in smart_folders.PRESET_NAMES.items()} == shown
    sharing = json.loads((FRONTEND / "vendor" / "nexteilen" / f"teilen.{language}.json").read_text(encoding="utf-8"))
    assert sharing["terms"]["sharedWithMe"] in smart_folders.RESERVED_NAMES
    assert export.WORDS[language]["shared"] == sharing["terms"]["sharedWithMe"]
    assert export.WORDS[language]["inbox"] == schluessel_store.INBOX_NAMES[language] == page["folders"]["inbox"]["name"]


# --- What people of each language get -----------------------------------------------------------------------------------


def account(language: str) -> Account:
    return Account(language="", browser_language=language)


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_account_gets_the_words_of_its_language(language):
    tag = f"{language}-{language.upper()}"
    assert notify.language_of(account(tag)) == export.language_of(account(tag)) == language
    assert notes.copy_suffix(account(tag)) == notes.COPY_SUFFIX[language]
    assert note_cards.INBOX_NAMES[language]
    assert set(mcp.LINES[language]) == set(mcp.LINES["en"])


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_day_is_written_as_the_language_does(language):
    assert share_page.day_text("2026-12-09", language) == {
        "de": "09.12.2026", "en": "Dec 9, 2026", "fr": "09/12/2026", "es": "09/12/2026"}[language]
    at = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    assert history._suffix(account(language), history._when_label(account(language), at)) == {
        "de": "(Fassung vom 9.12.2026)", "en": "(Version of Dec 9, 2026)", "fr": "(Version du 09/12/2026)",
        "es": "(Versión del 09/12/2026)"}[language]


def test_french_words_around_a_note_are_whole_sentences():
    """The article goes with the noun: "de la note", "d’une note inconnue"."""
    words = mcp.LINES["fr"]
    for form, whole in (("note", "Remplacer le texte de la note « Soupe »"),
                        ("untitled", "Remplacer le texte de la note sans titre"),
                        ("unknown", "Remplacer le texte d’une note inconnue")):
        named = words[f"{form}_dative"].format(title="Soupe")
        assert words["replace_note"].format(note_dative=named) == whole
    assert notify.summary([("+", "Œufs"), ("+", "a"), ("+", "b"), ("+", "c"), ("+", "d")], "fr") \
        == "+ Œufs, + a, + b, + c et 1 de plus"
