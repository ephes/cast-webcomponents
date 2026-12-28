"""No page is wider than its window. Safari's engine lays out columns differently, so it is the one that is asked."""

import json
import mimetypes
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from cast import devdata
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.urls import reverse
from PIL import Image as Picture
from playwright.sync_api import sync_playwright
from wagtail.images.models import Image

ORIGIN = "http://testserver"
WIDTHS = (320, 390, 768, 1024, 1280, 1680)
TEXT = "<p>" + "Every page is a printed form that the server has filled in. " * 8 + "</p>"
ALT = "A long description that stands in the place of the picture until the picture is there, and is much wider"

# What sticks out of the window, once with everything closed and once with every list and menu open.
TOO_WIDE = """() => {
  const root = document.documentElement
  const outside = () => {
    if (root.scrollWidth <= root.clientWidth) return null
    const beside = element => element.getBoundingClientRect().right > root.clientWidth + 1
    const first = [...document.querySelectorAll('body *')].find(beside)
    return `${root.scrollWidth - root.clientWidth}px, ${first?.localName}.${first?.className}`
  }
  const closed = outside()
  for (const details of document.querySelectorAll('details')) { details.removeAttribute('name'); details.open = true }
  return [closed, outside()].filter(Boolean)
}"""


@pytest.fixture
def pages(client, podcast):
    """Every kind of page as the server sends it, by its address."""
    blog, episode, _audio = podcast
    file = BytesIO()
    Picture.new("RGB", (600, 800), "teal").save(file, "PNG")
    picture = Image.objects.create(title=ALT, file=SimpleUploadedFile("tall.png", file.getvalue(), "image/png"))

    def gallery(count):
        pictures = [{"type": "item", "value": picture.pk}] * count
        return {"type": "gallery", "value": {"layout": "default", "gallery": pictures}}

    body = [
        {
            "type": "overview",
            "value": [
                {"type": "image", "value": picture.pk},
                {"type": "paragraph", "value": TEXT * 2},
                gallery(8),
                {"type": "paragraph", "value": TEXT},
                gallery(5),
                gallery(9),
                {"type": "image", "value": picture.pk},
                {"type": "code", "value": {"language": "python", "source": "print('wide')  # " + "x" * 300}},
                {"type": "paragraph", "value": TEXT * 3},
            ],
        }
    ]
    post = devdata.create_post(blog=blog, body=json.dumps(body), num=7)
    slug = {"slug": blog.slug}
    addresses = {
        "list": blog.url,
        "search": blog.url + "?search=printed",
        "nothing found": blog.url + "?search=nothing-has-this-word",
        "post": post.url,
        "episode": episode.url,
        "transcript": episode.get_transcript_url(),
        "subscribe": reverse("cast:feed_detail", kwargs=slug),
        "themes": reverse("cast:select-theme"),
    }
    pages = {}
    for name, address in addresses.items():
        address += ("&" if "?" in address else "?") + "theme=webcomponents"
        response = client.get(address)
        assert response.status_code == 200, name
        pages[name] = (address, response.content.decode())
    pages["error"] = ("/no-such-page/?theme=webcomponents", render_to_string("cast/webcomponents/404.html"))
    return pages


def test_no_page_is_wider_than_its_window(pages):
    html = {address: text for address, text in pages.values()}

    def answer(route):
        url = urlsplit(route.request.url)
        path = unquote(url.path)
        address = f"{url.path}?{url.query}"
        if url.netloc != "testserver":
            route.abort()
        elif address in html:
            route.fulfill(body=html[address], content_type="text/html; charset=utf-8")
        elif path.startswith("/static/") and (found := finders.find(path.removeprefix("/static/"))):
            route.fulfill(body=Path(found).read_bytes(), content_type=mimetypes.guess_type(path)[0])
        else:
            route.abort()  # Pictures too: Safari goes wrong while they are not there yet.

    too_wide = {}
    with sync_playwright() as playwright:
        if not Path(playwright.webkit.executable_path).exists():
            pytest.skip("needs WebKit: uv run playwright install webkit")
        browser = playwright.webkit.launch()
        page = browser.new_page()
        page.route("**/*", answer)
        for name, (address, _text) in pages.items():
            for width in WIDTHS:
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(ORIGIN + address)
                assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--ink')"), name
                if found := page.evaluate(TOO_WIDE):
                    too_wide[f"{name} at {width}"] = found
        browser.close()
    assert not too_wide
