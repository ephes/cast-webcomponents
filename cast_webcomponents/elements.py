"""Shadow roots of the elements, written by Django into the page.

The browser draws them before any script has run, so a player is in its place
at the first paint. The markup and texts have one source, the JavaScript file of
the element, which needs them on pages that Django does not write.
"""

import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from django.templatetags.static import static
from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import get_language

PATH = "cast_webcomponents/elements/"
FILES = Path(__file__).parent / "static" / PATH
TEXTS = re.compile(r"^const TEXTS = (\{.*?^\});", re.DOTALL | re.MULTILINE)
MARKUP = re.compile(r"^const (\w+) = /\* html \*/ `(.*?)`;", re.DOTALL | re.MULTILINE)


@cache
def element(name: str) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    """The texts of an element by language, and its pieces of markup by name."""
    source = (FILES / f"{name}.js").read_text("utf-8")
    texts = TEXTS.search(source)
    markup = {key: re.sub(r"\n\s*", "", value) for key, value in MARKUP.findall(source)}
    return json.loads(texts[1]) if texts else {}, markup


def shadow_root(name: str, piece: str, **values: Any) -> SafeString:
    """``<template shadowrootmode="open">`` with the markup of an element, in the language of the page."""
    texts, markup = element(name)
    words = texts.get((get_language() or "en")[:2]) or texts.get("en") or {}
    values = {"css": static(f"{PATH}{name}.css"), **words, **values}
    if "playThis" in values:
        values["playThis"] = values["playThis"].replace("{heading}", str(values.get("heading", "")))
    html = re.sub(r"%(\w+)%", lambda match: escape(values.get(match[1], "")), markup[piece])
    return mark_safe(f'<template shadowrootmode="open">{html}</template>')
