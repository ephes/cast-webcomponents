"""The German catalog is complete and used."""

import gettext
import re
from pathlib import Path

import pytest
from django.template.loader import render_to_string
from django.utils import translation

CATALOG = Path(__file__).parents[1] / "cast_webcomponents" / "locale" / "de" / "LC_MESSAGES" / "django.mo"
PLACEHOLDER = re.compile(r"%\(\w+\)s")


def test_every_text_is_translated_with_the_same_placeholders():
    entries = re.findall(
        r'^msgid ((?:".*"\n)+)msgstr ((?:".*"(?:\n|\Z))+)', CATALOG.with_suffix(".po").read_text("utf-8"), re.MULTILINE
    )
    assert len(entries) > 100
    for source, german in entries[1:]:
        assert german.strip() != '""', f"no translation: {source}"
        assert sorted(PLACEHOLDER.findall(source)) == sorted(PLACEHOLDER.findall(german))
    with CATALOG.open("rb") as handle:
        assert gettext.GNUTranslations(handle).gettext("Comments") == "Kommentare"


@pytest.mark.parametrize(("language", "text"), [("de", "Seite nicht gefunden"), ("en", "Page not found")])
def test_pages_speak_the_language_of_the_site(language, text):
    with translation.override(language):
        html = render_to_string("cast/webcomponents/404.html")
    assert f'<html lang="{language}">' in html
    assert f"<h1>{text}</h1>" in html
