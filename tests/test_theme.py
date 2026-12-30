"""The pages of the theme as Django delivers them."""

import gettext
import json
import re
from html import unescape
from pathlib import Path
from types import SimpleNamespace

import cast
import django
import pytest
from cast import devdata, filters
from cast.models import ChapterMark, Episode, NewsletterSettings
from cast.models.theme import get_required_template_names, get_template_base_dir_choices
from django.core.cache import cache
from django.template import Context, Template, engines
from django.template.loader import get_template, render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.safestring import mark_safe
from django_comments import get_model as get_comment_model
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import PageViewRestriction

import cast_webcomponents
from cast_webcomponents.elements import shadow_root
from cast_webcomponents.templatetags import cast_webcomponents as theme_tags

FRAGMENT = {"HTTP_HX_REQUEST": "true", "HTTP_HX_TARGET": "paging-area"}


def page_of(response, status=200) -> str:
    assert response.status_code == status
    html = response.content.decode()
    # <cast-pages> recognises a page of this theme by its sheet, and swaps exactly one.
    assert len(re.findall(r'<div class="sheet sheet--\w+"', html)) == 1
    assert html.count("<h1") == 1
    assert html.count('id="content"') == html.count('id="masthead"') == html.count("<cast-dock") == 1
    return html


def element(html: str, pattern: str) -> str:
    match = re.search(pattern, html, re.DOTALL)
    assert match is not None, pattern
    return match[0]


@pytest.fixture
def cover(podcast):
    """The cover of the podcast, large enough for every size.

    The caches know pictures by their number, which the next test uses again.
    """
    blog, _episode, _audio = podcast
    blog.cover_image = get_image_model().objects.create(title="Cover", file=get_test_image_file(size=(800, 800)))
    blog.cover_alt_text = "Two microphones"
    blog.save()
    cache.clear()
    yield blog.cover_image
    cache.clear()


def test_theme_is_discovered():
    assert "webcomponents" in dict(get_template_base_dir_choices())


@pytest.mark.parametrize("name", get_required_template_names())
def test_required_templates_exist(name):
    assert get_template(f"cast/webcomponents/{name}").origin.name.endswith(
        f"cast_webcomponents/templates/cast/webcomponents/{name}"
    )


@pytest.mark.parametrize("code", ["400", "403", "403_csrf", "404", "500"])
def test_error_pages_render_without_a_context(code):
    html = render_to_string(f"cast/webcomponents/{code}.html")
    assert '<div class="sheet sheet--error"' in html
    assert re.findall(r'<meta name="robots"[^>]*>', html) == ['<meta name="robots" content="noindex, nofollow">']


# List


def test_list_page(client, podcast):
    blog, episode, audio = podcast
    html = page_of(client.get(blog.url))
    assert "sheet--list" in html
    assert f'<h2><a href="{episode.url}">' in html
    player = element(html, r"<cast-player .*?</cast-player>")
    assert f'key="{audio.pk}"' in player and " compact>" in player
    # The files are the content of the element. Without a script the browser's own player takes over.
    assert re.search(r'</template>\s*<audio controls preload="none"><source src="[^"]+" type="audio/mpeg">', player)
    # The audio block in the body does not repeat the episode's player.
    assert html.count("<cast-player ") == 1
    assert '<meta name="description" content="About the show">' in html
    # A page without a CSRF token can be cached.
    assert "csrfmiddlewaretoken" not in html


def test_list_page_shows_the_cover_in_two_sizes(client, podcast, cover):
    blog, _episode, _audio = podcast
    small, large = (cover.get_rendition(spec) for spec in theme_tags.COVER_SPECS)
    tag = element(page_of(client.get(blog.url)), r'<img class="cover"[^>]*>')
    assert f'src="{small.url}" srcset="{small.url} 320w, {large.url} 640w"' in tag
    assert 'width="320" height="320" alt="Two microphones"' in tag


@pytest.mark.parametrize("stored", [None, *theme_tags.COVER_SPECS])
def test_list_page_survives_a_storage_that_does_not_answer(client, podcast, cover, monkeypatch, stored):
    class StorageError(Exception):
        """Like botocore's errors, no ``OSError``."""

    def fail(*args, **kwargs):
        raise StorageError("403")

    blog, _episode, _audio = podcast
    rendition = cover.get_rendition(stored) if stored else None
    monkeypatch.setattr(cover.file.storage.__class__, "_open", fail)
    html = page_of(client.get(blog.url))
    # The size that is there stands in for the other. Without any the page is that of a show without a cover.
    covers = re.findall(r'<img class="cover" src="([^"]*)" srcset="([^"]*)"', html)
    assert covers == ([(rendition.url, f"{rendition.url} {rendition.width}w")] if rendition else [])
    assert ("field--cover" in html) == bool(rendition)


def test_only_requests_for_the_list_get_the_fragment(client, podcast):
    blog, _episode, _audio = podcast
    fragment = client.get(blog.url, **FRAGMENT).content.decode()
    assert "<html" not in fragment and 'class="entries"' in fragment
    assert 'id="facets"' in fragment
    # Paging changes no filter.
    assert 'id="facets"' not in client.get(blog.url, {"page": 1}, **FRAGMENT).content.decode()


def test_search_and_filters_work_as_links_and_as_a_form(client, podcast):
    blog, episode, _audio = podcast
    episode.tags.add("Sound")
    episode.save()
    html = page_of(client.get(blog.url))
    assert '<a class="tick" href="?tag_facets=sound">Sound <small>1</small></a>' in html

    html = page_of(client.get(blog.url, {"tag_facets": "sound", "o": "visible_date"}))
    # The next search keeps the filters.
    assert '<input type="hidden" name="tag_facets" value="sound">' in html
    assert '<input type="hidden" name="o" value="visible_date">' in html
    # The active choice removes itself.
    assert '<a class="tick" href="?o=visible_date" aria-current="true">Sound' in html
    assert 'class="reset"' in html

    html = page_of(client.get(blog.url, {"search": "nothing-has-this-word"}))
    assert "No entries match" in html
    assert 'value="nothing-has-this-word"' in html


@pytest.mark.parametrize("newest_first", [True, False])
def test_months_begin_with_the_newest_in_every_django_cast(client, podcast, monkeypatch, newest_first):
    """django-cast listed the oldest month first until it changed its order during 0.2.71."""

    def choices(counts):
        months = sorted(counts.items(), reverse=newest_first)
        return [(f"{month:%Y-%m}", f"{month:%Y-%m} ({count})") for month, count in months]

    monkeypatch.setattr(filters.DateFacetFilter, "transform_facet_counts_to_choices", staticmethod(choices))
    blog, episode, _audio = podcast
    for number, (year, month) in enumerate([(2024, 2), (2023, 11), (2024, 10)], start=20):
        post = devdata.create_post(blog=blog, num=number)
        post.visible_date = episode.visible_date.replace(year=year, month=month, day=3)
        post.save()
    months = re.findall(r'<a class="tick" href="\?date_facets=([\d-]+)">', page_of(client.get(blog.url)))
    assert months == [f"{episode.visible_date:%Y-%m}", "2024-10", "2024-02", "2023-11"]


def test_filter_stays_when_the_search_finds_nothing_under_it(client, podcast):
    blog, episode, _audio = podcast
    episode.tags.add("Sound")
    episode.save()
    html = page_of(client.get(blog.url, {"tag_facets": "sound", "search": "nothing-has-this-word"}))
    assert '<input type="hidden" name="tag_facets" value="sound">' in html
    assert (
        '<a class="tick" href="?search=nothing-has-this-word" aria-current="true">sound <small>0</small></a>' in html
    )


def test_search_keeps_the_preview_of_the_theme(client, podcast):
    blog, _episode, _audio = podcast
    assert '<input type="hidden" name="theme" value="webcomponents">' in page_of(
        client.get(blog.url, {"theme": "webcomponents"})
    )


@pytest.mark.parametrize(
    ("body", "detail", "levels"),
    [
        ("<h3>A</h3><h3>B</h3><h4>C</h4><h3>D</h3>", True, "2232"),
        ("<h2>A</h2><h4>B</h4><h2>C</h2>", True, "232"),
        ("<h2>A</h2><h3>B</h3>", False, "34"),
    ],
)
def test_headings_of_a_body_do_not_skip_a_level(body, detail, levels):
    block = SimpleNamespace(render_as_block=lambda context: mark_safe(body))
    template = Template("{% load cast_webcomponents %}{% cast_webcomponents_block block %}")
    html = template.render(Context({"block": block, "render_detail": detail}))
    assert "".join(re.findall(r"<h(\d)", html)) == levels
    assert re.findall(r"<h(\d)", html) == re.findall(r"</h(\d)", html)


def test_fonts_of_a_block_come_with_it_and_listings_take_the_focus():
    template = Template("{% load cast_webcomponents %}{% cast_webcomponents_block block %}")

    def render(body):
        block = SimpleNamespace(render_as_block=lambda context: mark_safe(body))
        return template.render(Context({"block": block, "render_detail": True}))

    assert "preload" not in render("<p>Plain <br> <img src=x></p>")
    html = render("<blockquote>Said</blockquote>")
    assert html.count("preload") == 1 and "vordruck-entry-italic" in html
    assert '<div class="highlight" tabindex="0">' in render('<div class="highlight"><pre></pre></div>')


def test_only_the_first_picture_of_the_list_comes_first(client, podcast):
    blog, _episode, _audio = podcast
    body = json.dumps(devdata.add_image_to_body(body=devdata.create_python_body()))
    for number in range(2, 5):
        devdata.create_post(blog=blog, body=body, num=number)
    html = page_of(client.get(blog.url))
    images = re.findall(r"<img\b[^>]*>", html)
    assert len(images) == 3
    assert [("fetchpriority" in image, "loading" in image) for image in images] == [(True, False)] + [
        (False, True)
    ] * 2


def test_paging_keeps_the_filters(client, podcast, settings):
    settings.POST_LIST_PAGINATION = settings.CAST_POST_LIST_PAGINATION = 2
    blog, episode, _audio = podcast
    for number in range(2, 14):
        devdata.create_post(blog=blog, num=number)
    html = page_of(client.get(blog.url, {"o": "visible_date"}))
    paging = element(html, r'<nav class="paging".*?</nav>')
    assert 'rel="next" href="?page=2&amp;o=visible_date"' in paging
    assert 'rel="prev"' not in paging
    assert '<span aria-current="page">1</span>' in paging


@pytest.mark.parametrize("inherited", [True, False])
def test_restricted_podcast_shows_no_subscription_links(client, podcast, settings, inherited):
    settings.CAST_FOLLOW_LINKS = {"apple_podcasts": "https://podcasts.apple.com/us/podcast/demo/id1234"}
    blog, _episode, _audio = podcast
    assert "field--subscribe" in page_of(client.get(blog.url))
    page = blog.get_parent() if inherited else blog
    PageViewRestriction.objects.create(page=page, restriction_type=PageViewRestriction.LOGIN)
    client.force_login(blog.owner)
    html = page_of(client.get(blog.url))
    assert "field--subscribe" not in html
    assert "application/rss+xml" not in html


# Posts and episodes


def test_episode_page(client, podcast):
    _blog, episode, audio = podcast
    html = page_of(client.get(episode.url))
    assert "sheet--episode" in html
    assert html.count('<section class="player"') == 1
    player = element(html, r"<cast-player .*?</cast-player>")
    assert f'key="{audio.pk}"' in player and " bare from-address>" in player
    chapters = element(html, r'<details class="field chapters".*?</details>')
    assert '<a href="?t=10" data-at="10">' in chapters
    transcript = element(html, r'<details class="field transcript-field">.*?</details>')
    assert f'<a href="http://testserver{episode.get_transcript_url()}">' in transcript
    assert re.findall(r"<span>(\w+) <small>Host</small></span>", html) == ["Mara", "Tobias"]
    assert '"PodcastEpisode"' in html
    assert html.count('rel="canonical"') == 1


def test_chapters_start_at_machine_readable_times_in_german(client, podcast):
    _blog, episode, audio = podcast
    ChapterMark.objects.create(audio=audio, start="00:20:34.5", title="Third chapter")
    with translation.override("de"):
        html = page_of(client.get(episode.url))
    assert '<a href="?t=1234" data-at="1234.5"><time>20:34</time>' in html


def test_player_links_to_the_episode_and_saves_files(client, podcast):
    _blog, episode, _audio = podcast
    html = page_of(client.get(episode.url))
    assert re.search(r'<cast-player [^>]*href="[^"]*' + re.escape(episode.url.split("//")[-1].split("/", 1)[-1]), html)
    assert " download>MP3</a>" in html


def test_player_can_be_torn_out(client, podcast):
    _blog, episode, _audio = podcast
    html = page_of(client.get(episode.url))
    code = unescape(element(html, r"<code>.*?</code>")[6:-7])
    # Every address in it has to work from another site, and to outlive the next deployment.
    assert code.startswith(
        '<script type="module" src="http://testserver/static/cast_webcomponents/elements/player.js"></script>\n'
    )
    assert re.search(r'href="http://testserver/[^"]+"', code)
    assert re.search(r'<audio controls preload="none" src="http://testserver/media/[^"]+\.mp3"></audio>', code)
    assert f'<cast-copy class="needs-js" value="{element(html, r"<code>.*?</code>")[6:-7]}"' in html


@pytest.mark.parametrize(("language", "play"), [("en", "Play"), ("de", "Abspielen"), ("fr", "Play")])
def test_player_is_drawn_before_any_script(client, podcast, language, play):
    _blog, episode, _audio = podcast
    with translation.override(language):
        html = page_of(client.get(episode.url))
    root = element(html, r'<cast-player [^>]*>\s*<template shadowrootmode="open">.*?</template>')
    assert f'data-act="toggle" aria-label="{play}"' in root
    assert "elements/player.css" in root
    assert "%" not in re.sub(r'(href|max)="[^"]*"', "", root.split("shadowrootmode")[1])


def test_shadow_root_escapes_its_values():
    root = shadow_root("player", "COMPACT", heading='"><script>')
    assert "<script" not in root and "Play &quot;&gt;&lt;script&gt;" in root


def test_date_is_stamped_and_stays_readable(client, podcast):
    blog, episode, _audio = podcast
    html = page_of(client.get(episode.url))
    stamp = element(html, r"<cast-stamp .*?</cast-stamp>")
    assert f'office="{blog.title}"' in stamp
    assert re.search(r'</template><time datetime="[^"]+">\d+ \w+ \d{4}</time>', stamp)


def test_first_picture_comes_first_and_the_others_wait(client, written_post):
    html = page_of(client.get(written_post.url))
    images = re.findall(r"<img\b[^>]*>", html)
    assert len(images) >= 2
    assert 'fetchpriority="high"' in images[0] and "loading=" not in images[0]
    assert all('loading="lazy"' in image for image in images[1:])
    assert html.count('fetchpriority="high"') == 1


def test_phones_get_pictures_of_their_size(client, written_post):
    html = page_of(client.get(written_post.url))
    assert re.search(r' sizes="\(max-width: 600px\) min\(\d+px, calc\(75vw - 2\.3rem\)\), \d+px"', html)
    assert not re.search(r' sizes="\(max-width: 600px\) \d+px', html)


def test_gallery_links_to_the_pictures(client, written_post):
    html = page_of(client.get(written_post.url))
    gallery = element(html, r"<cast-gallery>.*?</cast-gallery>")
    link = element(gallery, r"<a\s[^>]*>")
    assert re.search(r'href="/media/[^"]+\.(jpg|jpeg|png)"', link)
    assert re.search(r'data-srcset="/media/[^"]+"', link) and re.search(r'data-width="\d+"', link)


def test_transcript_page_merges_segments_into_turns(client, podcast):
    _blog, episode, audio = podcast
    html = page_of(client.get(episode.get_transcript_url(), {"theme": "webcomponents"}))
    turns = element(html, r'<ol class="turns".*?</ol>')
    assert f'<cast-timeline class="turns-box" for="{audio.pk}">' in html
    assert turns.count('<li class="turn') == 2
    assert "<p>Hello. Welcome.</p>" in turns
    assert re.search(r'\?t=5">0:05</a>', turns)


def test_feed_has_the_content_without_the_theme(client, podcast):
    blog, _episode, _audio = podcast
    url = reverse("cast:podcast_feed_rss", kwargs={"slug": blog.slug, "audio_format": "mp3"})
    feed = client.get(url).content.decode()
    assert "<enclosure" in feed
    for part in ("cast-player", "cast-stamp", "<template"):
        assert part not in feed


def test_preview_shows_the_draft_and_stays_on_it(podcast):
    _blog, episode, _audio = podcast
    episode.title = "Unsaved title"
    response = episode.make_preview_request()
    response.render()
    html = page_of(response)
    assert "<h1>Unsaved title</h1>" in html
    assert '<cast-pages id="content" off>' in html


@pytest.mark.parametrize("with_audio", [True, False])
def test_preview_of_a_never_saved_episode(podcast, with_audio):
    blog, episode, audio = podcast
    # As Wagtail's "preview on create" does: an unsaved page placed below its parent.
    draft = Episode(
        title="Brand new",
        slug="brand-new",
        owner=episode.owner,
        podcast_audio=audio if with_audio else None,
        body=json.dumps(devdata.create_python_body()),
    )
    draft.depth = blog.depth + 1
    draft.path = blog.get_last_child()._inc_path()
    response = draft.make_preview_request()
    response.render()
    html = page_of(response)
    assert "<h1>Brand new</h1>" in html
    assert ("<cast-player " in html) is with_audio


# Comments


def comment_data(html: str, **changes) -> dict[str, str]:
    form = element(html, r'<form id="comment-form".*?</form>')
    data = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form))
    return {**data, "name": "Priya", "comment": "Good episode.", **changes}


def test_comment_without_a_script(client, podcast):
    _blog, episode, _audio = podcast
    html = page_of(client.get(episode.url))
    assert "No comments yet." in html
    action = re.search(r'id="comment-form"[^>]*?action="([^"]+)"', html, re.DOTALL)[1]
    response = client.post(action, comment_data(html))
    comment = get_comment_model().objects.get()
    assert response.status_code == 302
    assert response["Location"] == f"{episode.url}?c={comment.pk}"
    html = page_of(client.get(response["Location"]))
    assert f'<li id="c{comment.pk}"' in html and "Good episode." in html
    # The next comment does not carry the notices of this one.
    assert f'name="next" value="{episode.url}"' in html

    client.post(action, comment_data(html, parent=str(comment.pk), comment="Agreed."))
    html = page_of(client.get(episode.url))
    assert "comment--depth-1" in html


def test_closed_comments_have_no_buttons(client, podcast, monkeypatch):
    _blog, episode, _audio = podcast
    html = page_of(client.get(episode.url))
    client.post(re.search(r'id="comment-form"[^>]*?action="([^"]+)"', html, re.DOTALL)[1], comment_data(html))
    assert "data-reply=" in page_of(client.get(episode.url))
    monkeypatch.setattr("cast.comments.templatetags.fluent_comments_tags.comments_are_open", lambda page: False)
    html = page_of(client.get(episode.url))
    assert "Good episode." in html and "Comments are closed." in html
    assert "data-reply=" not in html and "comment-form" not in html


def test_held_comment_is_announced(client, podcast):
    _blog, episode, _audio = podcast
    assert "once it is approved" in page_of(client.get(episode.url, {"c": "5", "awaiting_approval": "1"}))
    assert "once it is approved" not in page_of(client.get(episode.url))


# Subscribe page and newsletter


def test_subscribe_page(client, podcast, settings):
    settings.CAST_FOLLOW_LINKS = {
        "apple_podcasts": "https://podcasts.apple.com/us/podcast/demo/id1234",
        "mastodon": "https://social.example/@show",
        "github": "javascript:alert(1)",
    }
    blog, _episode, _audio = podcast
    html = page_of(client.get(reverse("cast:feed_detail", kwargs={"slug": blog.slug}), {"theme": "webcomponents"}))
    assert "https://overcast.fm/itunes1234" in html
    assert 'href="https://social.example/@show" rel="me noopener"' in html
    assert "javascript:" not in html
    rows = re.findall(r'<th scope="row">(\w+)</th>', html)
    assert rows == ["MP3"]  # the only format every episode has
    assert "field--newsletter" not in html


def test_newsletter(client, podcast):
    blog, _episode, _audio = podcast
    newsletter = NewsletterSettings.for_site(blog.get_site())
    newsletter.enabled = True
    newsletter.save()
    html = page_of(client.get(reverse("cast:feed_detail", kwargs={"slug": blog.slug}), {"theme": "webcomponents"}))
    assert "cast-newsletter-form" in element(html, r'<section class="field field--newsletter".*?</section>')

    response = client.get(reverse("cast:newsletter-subscribe", kwargs={"slug": blog.slug}))
    html = page_of(response)
    assert "cast/webcomponents/newsletter/base.html" in [used.name for used in response.templates]
    assert re.findall(r'<meta name="robots"[^>]*>', html) == ['<meta name="robots" content="noindex">']


# Themes and pages of the site


def test_theme_menu(client, podcast):
    blog, _episode, _audio = podcast
    url = reverse("cast:select-theme")
    # The podcast uses this theme, the site another one: without ?theme= the menu would be that one's.
    assert (
        f'<cast-include always class="menu-panel" src="{url}?theme=webcomponents" select=".theme-form">'
        in client.get(blog.url).content.decode()
    )
    current = f"http://testserver{blog.url}?search=a&theme=plain"
    response = client.get(url, {"theme": "webcomponents"}, HTTP_HX_REQUEST="true", HTTP_REFERER=current)
    html = response.content.decode()
    assert html.count('class="theme-form"') == 1 and "<html" not in html
    # ?theme= would win over the choice that is about to be saved.
    assert f'name="next" value="{blog.url}?search=a"' in html
    assert re.search(r'value="webcomponents" aria-current="true"', html)
    response = client.post(url, {"template_base_dir": "plain", "next": blog.url})
    assert response.status_code == 302 and response["Location"] == blog.url
    assert 'class="sheet' not in client.get(blog.url).content.decode()


def test_theme_menu_ignores_the_address_of_another_host(client, db):
    html = client.get(
        reverse("cast:select-theme"),
        HTTP_HX_REQUEST="true",
        HTTP_REFERER="https://evil.example/page/",
        query_params={"theme": "webcomponents"},
    ).content.decode()
    assert f'name="next" value="{reverse("cast:select-theme")}"' in html


def test_theme_page_for_readers_without_a_script(client, db):
    page_of(client.get(reverse("cast:select-theme"), {"theme": "webcomponents"}))


def test_site_page_without_a_blog(rf, db):
    template = engines["django"].from_string(
        '{% extends "cast/webcomponents/base.html" %}{% block title %}Imprint{% endblock %}'
        "{% block content %}<h1>Imprint</h1>{% endblock %}"
        '{% block footer_links %}<a href="/imprint/">Imprint</a>{% endblock %}'
    )
    html = template.render({}, rf.get("/imprint/"))
    assert "<title>Imprint</title>" in html
    assert '<a href="/imprint/">Imprint</a>' in element(html, r'<footer class="site-foot">.*?</footer>')


def test_headings_of_a_site_follow_the_title():
    source = "{% filter cast_webcomponents_headings:2 %}<h4>A</h4><h5>B</h5><h4>C</h4>{% endfilter %}"
    assert Template("{% load cast_webcomponents %}" + source).render(Context()) == "<h3>A</h3><h4>B</h4><h3>C</h3>"


def test_german_texts_change_no_other_theme():
    """All apps share one catalog: a text that means something else here needs a context of its own."""

    def catalog(package):
        root = Path(package.__file__).parent
        path = next(path for path in (root / "locale", root / "conf/locale") if path.exists())
        with (path / "de/LC_MESSAGES/django.mo").open("rb") as handle:
            return gettext.GNUTranslations(handle)._catalog

    own = catalog(cast_webcomponents)
    for package in (cast, django):
        other = catalog(package)
        assert {text: own[text] for text in own.keys() & other.keys() if text and own[text] != other[text]} == {}


def test_german_labels_are_the_ones_of_the_theme():
    with translation.override("de"):
        assert "Mitwirkende" in render_to_string("cast/webcomponents/_contributors.html")
        assert translation.pgettext("cast-webcomponents", "Post") == "Beitrag"


def test_late_fonts_do_not_move_the_page():
    """A font that comes after the first paint may only be used under the names for the next page."""
    css = (Path(cast_webcomponents.__file__).parent / "static/cast_webcomponents/theme.css").read_text()
    faces = re.findall(r'@font-face \{\s*font-family: "(Vordruck[^"]*)";([^}]*)\}', css)
    swapped = {
        (family, file)
        for family, rules in faces
        if "swap" in rules
        for file in re.findall(r"[\w-]+(?=\.woff2)", rules)
    }
    assert swapped == {("Vordruck Entry Late", "vordruck-entry"), ("Vordruck Label Late", "vordruck-label")}
    # Both families have the same faces, or browsers make up a bold and an italic of their own.
    files = {
        name: sorted(re.findall(r"[\w-]+(?=\.woff2)", "".join(r for f, r in faces if f == name))) for name, _ in faces
    }
    assert files["Vordruck Entry"] == files["Vordruck Entry Late"]
    assert files["Vordruck Label"] == files["Vordruck Label Late"]
    first_page = element(css, r":root \{.*?\n\}")
    assert "Late" not in first_page and "Vordruck Entry" in first_page


@pytest.fixture
def small_pictures(monkeypatch):
    """django-cast's small pictures, written so that a test can see where they are."""
    calls = []

    def place_pictures(html, *, phone_picture="", posters=None):
        for large, small in (posters or {}).items():
            html = html.replace(large, small)
        return html.replace("<source", f'<source srcset="{phone_picture}"><source', 1) if phone_picture else html

    def find(name, result):
        return lambda page: calls.append(name) or result(page)

    fake = SimpleNamespace(
        phone_picture=find("phone", lambda page: "/small/phone.webp"),
        small_posters=find("posters", lambda page: {"/media/poster.jpg": "/small/poster.webp"}),
        place_pictures=place_pictures,
    )
    monkeypatch.setattr(theme_tags, "page_pictures", fake)
    return calls


def block_of(kind, html):
    return SimpleNamespace(block_type=kind, render_as_block=lambda context: mark_safe(html))


PICTURE = '<picture><source srcset="/media/large.avif"><img src="/media/large.jpg"></picture>'
VIDEO = '<video poster="/media/poster.jpg"></video>'


def rendered_blocks(blocks, **context):
    source = "{% load cast_webcomponents %}{% for b in blocks %}{% cast_webcomponents_block b %}|{% endfor %}"
    page = SimpleNamespace(body=[], podcast_audio=context.pop("audio", None))
    return Template(source).render(Context({"blocks": blocks, "page": page, **context})).split("|")[:-1]


def test_first_picture_and_posters_of_a_post_are_small(small_pictures):
    blocks = [block_of("paragraph", "<p>Hi</p>")] + [block_of("image", PICTURE), block_of("video", VIDEO)] * 2
    _text, first, video, second, other = rendered_blocks(blocks, render_detail=True)
    assert "/small/phone.webp" in first and 'fetchpriority="high"' in first
    assert "/small/" not in second
    assert "/small/poster.webp" in video and "/small/poster.webp" in other
    assert small_pictures == ["phone", "posters"], "once for a page"


def test_lists_and_episodes_keep_their_pictures(small_pictures):
    blocks = [block_of("image", PICTURE), block_of("video", VIDEO)]
    assert "/small/" not in "".join(rendered_blocks(blocks, render_detail=False, first_entry=True))
    assert small_pictures == []
    # The player stands above the text of an episode.
    picture, video = rendered_blocks(blocks, render_detail=True, audio=SimpleNamespace(duration=None))
    assert "/small/" not in picture and "/small/poster.webp" in video


@pytest.mark.parametrize(
    "link",
    [
        '<a href="/a.jpg"><picture><img src="a" alt=""></picture></a>',
        '<a href="/a.jpg" aria-label=""> <img src="a" alt=" "> </a>',
        '<a href="/a.jpg"><img src="a">&nbsp;</a>',
    ],
)
def test_links_to_pictures_without_a_text_get_a_name(link):
    (html,) = rendered_blocks([block_of("image", link)], render_detail=True)
    assert re.findall(r'aria-label="([^"]*)"', html) == ["Open image"]
    with translation.override("de"):
        assert 'aria-label="Bild öffnen"' in rendered_blocks([block_of("image", link)])[0]


@pytest.mark.parametrize(
    "link",
    [
        '<a href="/a.jpg"><img src="a" alt="A tree"></a>',
        '<a href="/a.jpg" title="A tree"><img src="a" alt=""></a>',
        '<a href="/a.jpg" aria-label="A tree"><img src="a" alt=""></a>',
        '<a href="/a.jpg"><img src="a" alt=""> A tree</a>',
        '<a href="/">A tree</a> <img src="a" alt="">',
    ],
)
def test_links_with_a_name_keep_it(link):
    assert "Open image" not in rendered_blocks([block_of("image", link)], render_detail=True)[0]


def test_videos_and_embedded_pages_below_the_first_picture_load_late():
    def late(*blocks, **context):
        found = []
        for html, source in zip(
            rendered_blocks([block_of("html", text) for text in blocks], **context), blocks, strict=True
        ):
            assert re.sub(r' (loading="lazy"|decoding="async"|fetchpriority="high"|title="[^"]*")', "", html) == source
            found += [
                name for name, waits in re.findall(r'<(\w+)(?: title="[^"]*")?( loading=.lazy.)?', html) if waits
            ]
        return found

    post = {"render_detail": True}
    episode = {"render_detail": True, "audio": SimpleNamespace(duration=None)}
    frame, video, image = '<iframe src="a">', '<video poster="b">', '<img src="c">'
    assert late(frame, video, video, **post) == ["iframe", "video"]
    assert late(image, video, frame, **post) == ["video", "iframe"]
    assert late(video, image, image, **post) == ["img"]
    assert late(video, **episode) == ["video"]
    # In a list only the first entry can be on the first screen.
    assert late(video, frame) == ["video", "iframe"]
    assert late(video, frame, first_entry=True) == ["iframe"]


@pytest.mark.parametrize(
    "html",
    [
        '<iframe title="Map" loading="eager" src="a">',
        """<iframe title="Note" loading="lazy" srcdoc="<img src='x'>"></iframe>""",
        '<script>const a = "<img src=x>"</script>',
        "<!-- <video poster=x> -->",
    ],
)
def test_what_says_how_it_loads_stays(html):
    assert rendered_blocks([block_of("html", html)], render_detail=True) == [html]


@pytest.mark.parametrize(
    ("attributes", "title"),
    [
        ('src="https://maps.example/a?b=1&amp;c=2" width="100%"', "Embedded page from maps.example"),
        ("src=//maps.example/a title=''", "Embedded page from maps.example"),
        ('src="/map.html"', "Embedded page"),
        ("""srcdoc="<p title='x'>Hi</p>\"""", "Embedded page"),
        ('src="https://[broken"', "Embedded page"),
        ('src="https://maps.example/" title="Way to the studio"', None),
        ('src="https://maps.example/" aria-label="Way to the studio"', None),
    ],
)
def test_embedded_pages_have_a_name(attributes, title):
    (html,) = rendered_blocks([block_of("html", f"<iframe {attributes}></iframe>")], render_detail=True)
    given = f' title="{title}"' if title else ""
    assert html == f'<iframe{given} loading="lazy" {attributes}></iframe>'
    if title:
        with translation.override("de"):
            german = rendered_blocks([block_of("html", f"<iframe {attributes}></iframe>")])[0]
        assert ' title="Eingebettete Seite' in german
