"""No page is wider than its window. Safari's engine lays out columns differently, so it is the one that is asked."""

import json
import mimetypes
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from cast import devdata
from cast.models import ChapterMark, Contributor, EpisodeContributor, PostCategory
from django.contrib.contenttypes.models import ContentType
from django.contrib.staticfiles import finders
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import render_to_string
from django.urls import reverse
from django_comments import get_model as get_comment_model
from PIL import Image as Picture
from wagtail.images.models import Image

ORIGIN = "http://testserver"
WIDTHS = (320, 390, 768, 1024, 1280, 1680)
TEXT = "<p>" + "Every page is a printed form that the server has filled in. " * 8 + "</p>"
ALT = "A long description that stands in the place of the picture until the picture is there, and is much wider"

WORD = "Donaudampfschifffahrts" * 4  # one word, much longer than a line on a phone

# What sticks out of the window, once with everything closed and once with every list and menu open. Then what
# sticks out of its own box, where it is cut off, and out of the gallery on the whole screen.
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
  const found = [closed, outside()]
  for (const box of document.querySelectorAll('.field:not(.field--date), .facet summary, .ticks, .turn, .comment')) {
    // A list with many choices goes on beside itself, whatever they are called.
    const boxes = box.matches('.ticks') ? [...box.children] : [box]
    const wide = boxes.some(one => one.scrollWidth > one.clientWidth + 1)
    if (wide) found.push(`in ${box.localName}.${box.className}`)
  }
  // Safari does not count what sticks out of columns.
  const beside = title => title.getBoundingClientRect().right > root.clientWidth + 1
  if ([...document.querySelectorAll('.chapters span')].some(beside)) found.push('chapters')
  const gallery = document.querySelector('cast-gallery')
  gallery?.show(0)
  const dialog = gallery?.shadowRoot.querySelector('dialog')
  if (dialog?.scrollWidth > dialog?.clientWidth) found.push('gallery')
  return found.filter(Boolean)
}"""


def use_long_words(blog, episode, audio):
    """One very long word in every place where an author or a reader can write one."""
    blog.title = episode.title = WORD
    blog.show_in_menus = True
    blog.save()
    episode.tags.add(WORD)
    episode.categories.add(PostCategory.objects.create(name=WORD, slug="long"))
    episode.save()
    ChapterMark.objects.create(audio=audio, start="00:00:20", title=WORD)
    contributor = Contributor.objects.create(slug="long", display_name=WORD)
    EpisodeContributor.objects.create(episode=episode, contributor=contributor, role="guest")
    segments = [{"start": "00:00:01.000", "start_ms": 1000, "end_ms": 3000, "speaker": WORD, "text": WORD}]
    audio.transcript.podlove.save("long.json", ContentFile(json.dumps({"transcripts": segments})))
    get_comment_model().objects.create(
        content_type=ContentType.objects.get_for_model(episode),
        object_pk=str(episode.pk),
        site_id=1,
        user_name=WORD[:50],
        comment=WORD,
    )


@pytest.fixture(params=["ordinary", "long words"])
def pages(request, client, podcast):
    """Every kind of page as the server sends it, by its address."""
    blog, episode, audio = podcast
    long = request.param == "long words"
    if long:
        use_long_words(blog, episode, audio)
    file = BytesIO()
    Picture.new("RGB", (600, 800), "teal").save(file, "PNG")
    picture = Image.objects.create(title=ALT, file=SimpleUploadedFile("tall.png", file.getvalue(), "image/png"))

    def gallery(count):
        pictures = [{"type": "item", "value": {"image": picture.pk, "caption": WORD if long else ""}}] * count
        return {"type": "gallery", "value": {"layout": "default", "gallery": pictures}}

    # Safari hyphenates headings; this one has no syllables.
    text = f'<h2><a href="/">{"W" * 60}</a></h2><p>{WORD}</p>' if long else TEXT
    body = [
        {
            "type": "overview",
            "value": [
                {"type": "image", "value": picture.pk},
                {"type": "paragraph", "value": TEXT * 2},
                gallery(8),
                {"type": "paragraph", "value": text},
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
    if long:
        addresses["one category"] = blog.url + "?category_facets=long"
    pages = {}
    for name, address in addresses.items():
        address += ("&" if "?" in address else "?") + "theme=webcomponents"
        response = client.get(address)
        assert response.status_code == 200, name
        pages[name] = (address, response.content.decode())
    if long:  # the player as it stands on a page of somebody else
        files = "/static/cast_webcomponents"
        head = f'<!DOCTYPE html><link rel="stylesheet" href="{files}/theme.css">'
        script = f'<script type="module" src="{files}/elements/player.js"></script>'
        player = f'<cast-player heading="{WORD}" show="{WORD}" seconds="60"><audio></audio></cast-player>'
        footer = f'<footer class="site-foot"><p><a href="/">{WORD}</a></p></footer>'
        pages["player"] = ("/elsewhere/?", f"{head}{script}<main>{player}</main>{footer}")
        heading = f'<div class="sheet sheet--plain"><main><h1>{WORD}</h1><h2><a href="/">{WORD}</a></h2></main></div>'
        pages["site page"] = ("/imprint/?", head + heading)
    pages["error"] = ("/no-such-page/?theme=webcomponents", render_to_string("cast/webcomponents/404.html"))
    return pages


def test_no_page_is_wider_than_its_window(pages, browsers):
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
    page = browsers("webkit").new_page()
    page.route("**/*", answer)
    for name, (address, _text) in pages.items():
        for width in WIDTHS:
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(ORIGIN + address)
            assert page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--ink')"), name
            if found := page.evaluate(TOO_WIDE):
                too_wide[f"{name} at {width}"] = found
    page.close()
    assert not too_wide
