"""Template tags of the theme: everything the pages need that django-cast does not put into the context."""

import re
from html import unescape
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit

from cast import page_pictures
from cast.blog_index import public_posts
from cast.follow_links import get_follow_links
from cast.models import Episode
from cast.newsletter.mail import enabled_newsletter_site_for, newsletter_template_names
from cast.player import build_player_payload, build_sources
from cast.renditions import get_rendition_or_none
from cast.templatetags.cast_newsletter import newsletter_signup_form
from django import template
from django.conf import settings
from django.db.models import Count, Q
from django.template import Context
from django.template.loader import select_template
from django.templatetags.static import static
from django.urls import NoReverseMatch, reverse
from django.utils.encoding import escape_uri_path
from django.utils.html import escape, format_html, strip_tags
from django.utils.safestring import mark_safe
from django.utils.text import Truncator
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from ..elements import PATH, shadow_root

THEME = "webcomponents"

register = template.Library()


# Links


# Parameters that show a page in another theme once.
PREVIEW = ("theme", "template_base_dir")


def without_theme_preview(request: Any) -> str:
    """The address of the page without ``?theme=``, which would win over the reader's saved choice."""
    params = request.GET.copy()
    for name in PREVIEW:
        params.pop(name, None)
    path = escape_uri_path(request.path)
    return f"{path}?{params.urlencode()}" if params else path


@register.simple_tag(takes_context=True)
def cast_webcomponents_theme_return(context: Context) -> str:
    """Where the theme menu leads back to: the page the reader is on.

    The menu fetches this page, and its link opens it. Both name the page they
    come from as the referrer. django-cast checks the host again before it redirects.
    """
    request = context["request"]
    current = urlsplit(request.headers.get("Referer", ""))
    if current.path and current.path != request.path and current.netloc == request.get_host():
        params = [part for part in current.query.split("&") if part and part.split("=")[0] not in PREVIEW]
        return f"{current.path}?{'&'.join(params)}" if params else current.path
    return without_theme_preview(request)


PLATFORMS = (
    ("apple_podcasts", "Apple Podcasts"),
    ("overcast", "Overcast"),
    ("pocket_casts", "Pocket Casts"),
    ("spotify", "Spotify"),
    ("youtube", "YouTube"),
    ("castro", "Castro"),
)
FOLLOW_LINKS = (
    ("mastodon", "Mastodon", "me"),
    ("bluesky", "Bluesky", ""),
    ("github", "GitHub", ""),
    ("linkedin", "LinkedIn", ""),
)
# Preference order for the recommended feed. M4A (AAC) sounds better than MP3 at
# the same size and plays in every common podcast app.
PODCAST_FORMATS = ("m4a", "mp3", "oga", "opus")


def safe_link(value: Any, *, schemes: tuple[str, ...] = ("https", "http")) -> str:
    """A configured link if it is an address of the site or has one of the allowed schemes, else ``""``."""
    if not isinstance(value, str) or "\\" in value or re.search(r"[\s\x00-\x1f\x7f]", value):
        return ""
    try:
        url = urlsplit(value)
    except ValueError:
        return ""
    if url.scheme:
        return value if url.scheme in schemes and (url.netloc or url.path) else ""
    return value if value.startswith("/") and not value.startswith("//") else ""


def reverse_or_empty(name: str, **kwargs: Any) -> str:
    try:
        return reverse(f"cast:{name}", kwargs=kwargs)
    except NoReverseMatch:
        return ""


def _follow_links(context: Context) -> dict[str, str]:
    links = context.get("follow_links")
    return links if links is not None else get_follow_links(context.get("blog"))


@register.simple_tag(takes_context=True)
def cast_webcomponents_follow_links(context: Context) -> list[dict[str, str]]:
    """The configured profiles, then the e-mail address."""
    links = _follow_links(context)
    found = [
        {"label": label, "url": url, "rel": rel}
        for key, label, rel in FOLLOW_LINKS
        if (url := safe_link(links.get(key)))
    ]
    if email := safe_link(links.get("email"), schemes=("mailto",)):
        found.append({"label": _("E-mail"), "url": email, "rel": ""})
    return found


@register.simple_tag(takes_context=True)
def cast_webcomponents_subscribe_url(context: Context) -> str:
    """The subscribe (or feeds) page of the blog, or ``""``; a restricted blog has no public feeds."""
    blog = context.get("blog")
    if not feeds_are_public(blog):
        return ""
    links = _follow_links(context)
    if url := safe_link(links.get("feed_detail")):
        return url
    slug = getattr(blog, "slug", "")
    return reverse_or_empty("feed_detail", slug=slug) if slug else ""


@register.simple_tag(takes_context=True)
def cast_webcomponents_platforms(context: Context) -> list[dict[str, str]]:
    """Links that open the show in podcast apps. Several apps find it by its Apple number."""
    blog = context.get("blog")
    if not is_podcast(blog) or not feeds_are_public(blog):
        return []
    links = dict(_follow_links(context))
    for key in ("apple_podcasts", "spotify", "youtube"):
        links[key] = links.get(key) or context.get(f"{key}_url") or ""
    if match := re.search(r"/id([0-9]+)(?:/|$)", urlsplit(str(links["apple_podcasts"])).path):
        links.setdefault("overcast", f"https://overcast.fm/itunes{match[1]}")
        links.setdefault("pocket_casts", f"https://pca.st/itunes/{match[1]}")
        links.setdefault("castro", f"https://castro.fm/itunes/{match[1]}")
    return [{"label": label, "url": url} for key, label in PLATFORMS if (url := safe_link(links.get(key)))]


@register.simple_tag
def cast_webcomponents_podcast_formats(blog: Any) -> list[str]:
    """Audio formats that every episode of the podcast has, the recommended one first."""
    blog = getattr(blog, "specific", blog)
    if not is_podcast(blog):
        return []
    episodes = public_posts(Episode.objects.using(blog._state.db).live().descendant_of(blog)).filter(
        podcast_audio__isnull=False
    )
    counts = episodes.aggregate(
        total=Count("pk"),
        **{name: Count("pk", filter=~Q(**{f"podcast_audio__{name}": ""})) for name in PODCAST_FORMATS},
    )
    return [name for name in PODCAST_FORMATS if counts["total"] and counts[name] == counts["total"]]


def feeds_are_public(blog: Any) -> bool:
    return blog is not None and not (hasattr(blog, "get_view_restrictions") and blog.get_view_restrictions().exists())


def is_podcast(blog: Any) -> bool:
    return bool(getattr(getattr(blog, "specific", blog), "is_podcast", False))


@register.filter
def cast_webcomponents_is_podcast(blog: Any) -> bool:
    """A post can carry the base Blog page instead of its Podcast subtype."""
    return is_podcast(blog)


@register.simple_tag(takes_context=True)
def cast_webcomponents_newsletter_form(context: Context, blog: Any = None) -> str:
    """django-cast's newsletter signup form, or ``""`` while the blog's site has no newsletter.

    The form is written in the newsletter's language, which may differ from the
    page's, so its wrapper says which one it is.
    """
    blog = blog or context.get("blog")
    newsletter_site = enabled_newsletter_site_for(blog) if blog is not None else None
    if newsletter_site is None or not (form := newsletter_signup_form(context, blog)):
        return ""
    form_template = select_template(newsletter_template_names(newsletter_site.language, "form.html"))
    language = form_template.origin.template_name.split("/")[-2]
    return format_html('<div lang="{}">{}</div>', language, form)


# Pages


@register.simple_tag(takes_context=True)
def cast_webcomponents_description(context: Context) -> str:
    """The description of the page for search engines, in plain text."""
    page, blog = context.get("page"), context.get("blog")
    for value in (
        getattr(page, "teaser", ""),
        getattr(page, "search_description", ""),
        getattr(page, "description", ""),
        getattr(page, "title", "") or getattr(blog, "description", ""),
    ):
        if text := " ".join(strip_tags(str(value or "")).split()):
            return Truncator(unescape(text)).chars(300)
    return ""


COVER_SPECS = ("fill-320x320|format-webp", "fill-640x640|format-webp")


@register.simple_tag
def cast_webcomponents_covers(page: Any) -> list[Any]:
    """The cover of a blog or podcast in its sizes, the small one first.

    A size that cannot be made is left out, because the page works without it:
    the original may be broken, or the media storage may not answer.
    """
    image = getattr(page, "cover_image", None)
    return [cover for spec in COVER_SPECS if image and (cover := get_rendition_or_none(image, spec))]


@register.simple_tag
def cast_webcomponents_entry(page: Any) -> dict[str, Any]:
    """The facts of a post that its template does not get: its audio, episode number and duration."""
    page = getattr(page, "specific", page)
    audio = getattr(page, "podcast_audio", None)
    seconds = _seconds(audio)
    return {
        "audio": audio,
        "number": getattr(page, "episode_number", None),
        "duration": clock(seconds) if seconds else "",
    }


@register.simple_tag
def cast_webcomponents_terms(page: Any) -> list[dict[str, str]]:
    """Categories and tags of a post with the query that lists the other posts under them."""
    if page.pk is None:
        return []
    terms = [("category_facets", term) for term in page.categories.all()]
    terms += [("tag_facets", term) for term in page.tags.all()]
    return [{"name": term.name, "query": urlencode({facet: term.slug})} for facet, term in terms]


# Tags with what is in their quotes; comments, scripts and styles are passed over as a whole.
MEDIA = re.compile(
    r"""<!--.*?-->|<(script|style)\b.*?</\1\s*>|<(?P<name>img|video|iframe)\b(?P<rest>(?:[^>"']|"[^"]*"|'[^']*')*)""",
    re.IGNORECASE | re.DOTALL,
)
LOADING = re.compile(r"\sloading\s*=", re.IGNORECASE)
# The width django-cast gives for pictures on phones. The text of this theme is narrower: the window less
# 3.1rem. Three quarters of that are given, because browsers take the next larger file: at 2 or 3 pixels
# per point nobody sees the difference, and the first picture is there much sooner.
PHONE_WIDTH = re.compile(r'(?<= sizes="\(max-width: 600px\) )(\d+px)(?=,)')
FONTS = {
    "italic": re.compile(r"<(?:i|em|cite|blockquote)(?:\s[^>]*)?>", re.IGNORECASE),
    "bold": re.compile(r"<(?:b|strong)(?:\s[^>]*)?>", re.IGNORECASE),
}


@register.filter(is_safe=True)
def cast_webcomponents_fonts(html: str) -> str:
    """Fetch the italic and the bold font together with the text that uses them.

    Most pages need neither. Where they are used, they have to arrive with the
    text: a line that breaks anew moves everything below it. The preload sits
    inside the first such element, where no rule for neighbours sees it.
    """
    for name, tag in FONTS.items():
        url = static(f"cast_webcomponents/fonts/vordruck-entry-{name}.woff2")
        preload = f'<link rel="preload" href="{url}" as="font" type="font/woff2" crossorigin>'
        html = tag.sub(lambda match, preload=preload: match[0] + preload, html, count=1)
    return html


HEADING = re.compile(r"<(/?)h([1-6])(?=[\s>])", re.IGNORECASE)


def headings_below(title: int, html: str, outline: list[int]) -> str:
    """Give the headings the levels that follow a title.

    Screen readers move by headings. Bodies often begin with a third level, or
    skip one: the levels that are there follow each other below the title.
    ``outline`` holds the open levels, for texts that come in several pieces.
    """

    def level(match: re.Match[str]) -> str:
        if not match[1]:
            while outline and outline[-1] >= int(match[2]):
                outline.pop()
            outline.append(int(match[2]))
        return f"<{match[1]}h{min(title + len(outline), 6)}"

    return HEADING.sub(level, html)


@register.filter(is_safe=True)
def cast_webcomponents_headings(html: str, title: int) -> str:
    """The same for a site's own templates: ``{% filter cast_webcomponents_headings:2 %}…{% endfilter %}``."""
    return headings_below(title, html, [])


LINK = re.compile(r"""<a\b((?:[^>"']|"[^"]*"|'[^']*')*)>(.*?)</a\s*>""", re.IGNORECASE | re.DOTALL)
# Something that names a link to a picture: an alternative text, a label or a title that is not empty.
NAME = re.compile(
    r"""\s(?:alt|title|aria-label|aria-labelledby)\s*=\s*(?:"\s*[^"\s]|'\s*[^'\s]|[^"'\s>])""", re.IGNORECASE
)


def name_picture_links(html: str) -> str:
    """Name the links around pictures without an alternative text, or screen readers read out their addresses."""

    def named(match: re.Match[str]) -> str:
        attributes, content = match.groups()
        if "<img" not in content or NAME.search(match[0]) or unescape(strip_tags(content)).strip():
            return match[0]
        # An empty label would come first and win.
        attributes = re.sub(r"""\saria-label\s*=\s*(?:"\s*"|'\s*')""", "", attributes, flags=re.IGNORECASE)
        return format_html(
            '<a{} aria-label="{}">{}</a>',
            mark_safe(attributes),
            pgettext("cast-webcomponents", "Open image"),
            mark_safe(content),
        )

    return LINK.sub(named, html)


ATTRIBUTE = re.compile(r"""([^\s"'>/=]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?""")


def frame_title(attributes: str) -> str:
    """The attribute that names an embedded page after the site it comes from, or ``""`` if it has a name."""
    given = {name.lower(): unescape(value.strip("\"'")).strip() for name, value in ATTRIBUTE.findall(attributes)}
    if any(given.get(name) for name in ("title", "aria-label", "aria-labelledby")):
        return ""
    try:
        host = urlsplit(given.get("src", "")).hostname
    except ValueError:  # not an address
        host = None
    title = _("Embedded page from %(host)s") % {"host": host} if host else _("Embedded page")
    return format_html(' title="{}"', title)


def has_player(context: Context) -> bool:
    """Whether a player stands above the text, so that no picture of the text is on the first screen."""
    return bool(getattr(getattr(context["page"], "specific", context["page"]), "podcast_audio", None))


def first_pictures_from_the_site(context: Context, block: Any, html: str) -> str:
    """On the page of a post, take the picture on the first screen and the posters of videos from the site itself.

    django-cast has small copies of them for phones, which need no connection to
    another host. Sites offer them with ``cast.picture_urls``. The player of an
    episode stands above its text, so there the picture is not on the first screen.
    """
    kind = getattr(block, "block_type", None)
    if not context.get("render_detail") or kind not in ("image", "video"):
        return html
    page, found = context["page"], context.render_context.setdefault("page_pictures", {})
    if kind == "video":
        if "posters" not in found:
            found["posters"] = page_pictures.small_posters(page)
        return page_pictures.place_pictures(html, posters=found["posters"])
    if "phone" in found:
        return html
    found["phone"] = "" if has_player(context) else page_pictures.phone_picture(page)
    return page_pictures.place_pictures(html, phone_picture=found["phone"])


@register.simple_tag(takes_context=True)
def cast_webcomponents_block(context: Context, block: Any) -> str:
    """Render a block of the body; what is below the first screen loads when the reader gets near it.

    The first picture of a page is probably its largest element, so it comes
    first instead. So does the poster of a video that nothing else stands above.
    Embedded pages always wait: they bring scripts and pictures of their own.
    django-cast's blocks have no say in this, and sites may override their
    templates, so the attributes are added to the finished markup.
    """
    html = (
        str(block.render_as_block(context=context.flatten())) if hasattr(block, "render_as_block") else escape(block)
    )
    html = first_pictures_from_the_site(context, block, name_picture_links(html))
    # In a list only the first entry can hold it.
    above = context.get("render_detail") or context.get("first_entry")
    seen = context.render_context.setdefault(MEDIA, {"img": not above, "any": not above})

    def attributes(match: re.Match[str]) -> str:
        name = (match["name"] or "").lower()
        if not name:
            return match[0]
        first = not seen["any"]
        # New attributes stand before the address, or the browser may ask for it first.
        tag = f"<{match['name']}"
        if name == "iframe":
            tag += frame_title(match["rest"])
        else:
            seen["any"] = True
        if LOADING.search(match["rest"]):
            return tag + match["rest"]
        if name == "img":
            first, seen["img"] = not seen["img"], True
            return tag + (' fetchpriority="high"' if first else ' loading="lazy" decoding="async"') + match["rest"]
        if name == "video" and first and not (context.get("render_detail") and has_player(context)):
            return match[0]
        return f'{tag} loading="lazy"{match["rest"]}'

    title = 1 if context.get("render_detail") else 2
    html = headings_below(title, html, context.render_context.setdefault(HEADING, []))
    html = cast_webcomponents_fonts(html)
    # A listing that scrolls sideways has to be reachable with the keyboard.
    html = html.replace('<div class="highlight">', '<div class="highlight" tabindex="0">')
    html = PHONE_WIDTH.sub(r"min(\1, calc(75vw - 2.3rem))", html)
    return mark_safe(MEDIA.sub(attributes, html))


# Audio


def clock(seconds: float | int | None) -> str:
    """``3723`` as ``1:02:03``, ``63`` as ``1:03``."""
    if seconds is None:
        return ""
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


def _seconds(audio: Any) -> int | None:
    duration = getattr(audio, "duration", None)
    return int(duration.total_seconds()) or None if duration is not None else None


@register.filter
def cast_webcomponents_suffix(url: str) -> str:
    """The format of an audio file by its name, such as ``M4A``."""
    return urlsplit(url).path.rpartition(".")[2].upper()


@register.simple_tag(takes_context=True)
def cast_webcomponents_player(context: Context, audio: Any, page: Any) -> dict[str, Any] | None:
    """What the page's player needs; None without a playable file."""
    request = context.get("request")
    if context.get("render_detail"):
        payload = build_player_payload(audio, post=page, request=request)
        sources, chapters, poster = payload["sources"], payload["chapters"], payload["poster"]
    else:
        sources, chapters, poster = build_sources(audio, request), [], ""
    if not sources:
        return None
    seconds = _seconds(audio)
    return {
        "id": audio.pk,
        "title": getattr(page, "title", "") or getattr(audio, "title", ""),
        "url": getattr(page, "page_url", "") or page.get_url(request) or "",
        "show": getattr(context.get("blog"), "title", ""),
        "poster": poster,
        "sources": sources,
        "seconds": seconds or 0,
        "duration": clock(seconds) if seconds else "",
        "chapters": [
            {**chapter, "seconds": int(chapter["start"]), "clock": clock(chapter["start"])} for chapter in chapters
        ],
    }


@register.simple_tag
def cast_webcomponents_player_root(player: dict[str, Any], compact: bool = False) -> str:
    """The shadow root of ``<cast-player>``."""
    values = {
        "heading": player["title"],
        "show": player["show"],
        "href": player["url"],
        "max": player["seconds"] or 1,
        "duration": player["duration"],
    }
    return shadow_root("player", "COMPACT" if compact else "PLAYER", **values)


@register.simple_tag
def cast_webcomponents_stamp_root(office: str = "") -> str:
    """The shadow root of ``<cast-stamp>``."""
    return shadow_root("stamp", "STAMP", office=office)


EMBED = """\
<script type="module" src="{script}"></script>
<cast-player heading="{heading}" show="{show}"
  href="{href}"{seconds}>
  <audio controls preload="none" src="{audio}"></audio>
</cast-player>"""


@register.simple_tag(takes_context=True)
def cast_webcomponents_embed(context: Context, player: dict[str, Any]) -> str:
    """The HTML that puts the player of an episode into any other page."""
    absolute = context["request"].build_absolute_uri
    # The name without a hash: the copies outside have to survive the next deployment.
    script = absolute(urljoin(settings.STATIC_URL, f"{PATH}player.js"))
    values = {
        "script": script,
        "heading": player["title"],
        "show": player["show"],
        "href": absolute(player["url"]),
        "audio": absolute(player["sources"][0]["src"]),
    }
    seconds = f' seconds="{player["seconds"]}"' if player["seconds"] else ""
    return EMBED.format(seconds=seconds, **{name: escape(value) for name, value in values.items()})


# Transcripts

# A long monologue still gets a time to jump to about every minute.
TURN_SECONDS = 60


def _timestamp(segment: dict[str, Any]) -> float | None:
    start = segment.get("start_ms")
    if isinstance(start, int | float) and not isinstance(start, bool):
        return start / 1000
    match = re.fullmatch(r"(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)", str(segment.get("start") or ""))
    return int(match[1] or 0) * 3600 + int(match[2]) * 60 + float(match[3]) if match else None


@register.simple_tag
def cast_webcomponents_turns(transcript: Any) -> list[dict[str, Any]]:
    """Merge the short segments of a transcript into turns: one speaker, at most about a minute.

    Transcripts have thousands of segments. One element each makes the page
    several times larger and slower than its text.
    """
    segments = transcript.get("transcripts") if isinstance(transcript, dict) else None
    turns: list[dict[str, Any]] = []
    for segment in segments if isinstance(segments, list) else []:
        text = str(segment.get("text") or "").strip() if isinstance(segment, dict) else ""
        if not text:
            continue
        speaker = str(segment.get("speaker") or segment.get("voice") or "").strip()
        start = _timestamp(segment)
        last = turns[-1] if turns else None
        if (
            last is not None
            and last["speaker"] == speaker
            and (start is None or last["start"] is None or start - last["start"] < TURN_SECONDS)
        ):
            last["parts"].append(text)
            continue
        turns.append(
            {
                "speaker": speaker,
                "same_speaker": last is not None and last["speaker"] == speaker,
                "start": start,
                "seconds": int(start) if start is not None else None,
                "clock": clock(start),
                "parts": [text],
            }
        )
    for turn in turns:
        turn["text"] = " ".join(turn.pop("parts"))
    return turns


# Search and filters

FACETS = ("category_facets", "tag_facets", "date_facets")
COUNTED_LABEL = re.compile(r"(?P<label>.*) \((?P<count>\d+)\)", re.DOTALL)


@register.simple_tag(takes_context=True)
def cast_webcomponents_facets(context: Context, filterset: Any) -> list[dict[str, Any]]:
    """The facets of the post list with their options as links; the active option's link removes it."""
    request = context.get("request")
    form = getattr(filterset, "form", None)
    if request is None or form is None:
        return []
    facets = []
    for name in FACETS:
        if name not in form.fields:
            continue
        active = request.GET.get(name, "")
        options = []
        for value, text in form.fields[name].choices:
            if not value:
                continue
            match = COUNTED_LABEL.fullmatch(str(text))
            params = request.GET.copy()
            params.pop("page", None)
            params[name] = value
            selected = str(value) == active
            if selected:
                del params[name]
            options.append(
                {
                    "value": value,
                    "label": match["label"] if match else str(text),
                    "count": int(match["count"]) if match else None,
                    "selected": selected,
                    "url": f"?{params.urlencode()}" if params else request.path,
                }
            )
        if name == "date_facets":
            # The newest month first, in whichever order django-cast lists them.
            options.sort(key=lambda option: option["value"], reverse=True)
        else:
            options.sort(key=lambda option: (-(option["count"] or 0), option["label"].lower()))
        if active and not any(option["selected"] for option in options):
            # The search leaves nothing under the chosen filter: it stays, so the reader can remove it.
            params = request.GET.copy()
            params.pop("page", None)
            del params[name]
            url = f"?{params.urlencode()}" if params else request.path
            options.insert(0, {"value": active, "label": active, "count": 0, "selected": True, "url": url})
        if options:
            facets.append(
                {
                    "name": name,
                    "label": {"category_facets": _("Categories"), "tag_facets": _("Tags"), "date_facets": _("Month")}[
                        name
                    ],
                    "options": options,
                    "active": next((option for option in options if option["selected"]), None),
                }
            )
    return facets


@register.simple_tag
def cast_webcomponents_total(filterset: Any) -> int | None:
    """How many posts the search and filters leave: the months already count them."""
    form = getattr(filterset, "form", None)
    if form is None or "date_facets" not in form.fields:
        return None
    counts = [COUNTED_LABEL.fullmatch(str(text)) for value, text in form.fields["date_facets"].choices if value]
    return sum(int(match["count"]) for match in counts if match)


@register.simple_tag(takes_context=True)
def cast_webcomponents_ordering(context: Context) -> dict[str, str | bool]:
    """Links for the two sort orders of the post list."""
    request = context["request"]
    params = request.GET.copy()
    params.pop("page", None)
    oldest_first = params.get("o") == "visible_date"
    params.pop("o", None)
    newest_url = f"?{params.urlencode()}" if params else request.path
    params["o"] = "visible_date"
    return {"oldest_first": oldest_first, "newest_url": newest_url, "oldest_url": f"?{params.urlencode()}"}


@register.simple_tag(takes_context=True)
def cast_webcomponents_has_filters(context: Context) -> bool:
    params = context["request"].GET
    return any(params.get(name) for name in ("search", *FACETS))


# Comments

MAX_REPLY_DEPTH = 3


@register.simple_tag(takes_context=True)
def cast_webcomponents_comments(context: Context, page: Any) -> list[dict[str, Any]]:
    """The visible comments of a page, replies directly after the comment they answer, with their depth."""
    from cast.comments import author_edits
    from django_comments.templatetags.comments import CommentListNode

    request = context.get("request")
    listed = CommentListNode(object_expr=template.Variable("target")).get_queryset(Context({"target": page}))
    comments = list(listed)
    known = {comment.pk for comment in comments}
    children: dict[Any, list[Any]] = {}
    for comment in sorted(comments, key=lambda comment: (comment.submit_date, comment.pk)):
        parent = getattr(comment, "parent_id", None)
        # A reply to a hidden comment stays readable at the top level.
        children.setdefault(parent if parent in known else None, []).append(comment)
    edited = author_edits.edited_pks_for([comment.pk for comment in comments]) if comments else set()
    rows: list[dict[str, Any]] = []
    stack = [(comment, 0) for comment in reversed(children.get(None, []))]
    while stack:
        comment, depth = stack.pop()
        flags = author_edits.comment_action_context(request, comment, edited) if request is not None else {}
        rows.append({"comment": comment, "depth": min(depth, MAX_REPLY_DEPTH), **flags})
        stack.extend((child, depth + 1) for child in reversed(children.get(comment.pk, [])))
    return rows


@register.simple_tag(takes_context=True)
def cast_webcomponents_comment_next(context: Context) -> str:
    """Where the stock comment view leads back to: this page, without the notice of an earlier comment."""
    request = context["request"]
    params = request.GET.copy()
    for name in ("c", "awaiting_approval"):
        params.pop(name, None)
    path = escape_uri_path(request.path)
    return f"{path}?{params.urlencode()}" if params else path


# Theme and layout


@register.simple_tag
def cast_webcomponents_scripts() -> list[str]:
    """The addresses of the theme's modules. None imports another, so each keeps its own hashed name."""
    elements = [f"{PATH}{name}.js" for name in ("player", "timeline", "stamp", "gallery")]
    return [static(path) for path in ("cast_webcomponents/theme.js", *elements)]


@register.filter
def cast_webcomponents_theme_name(slug: str) -> str:
    """How themes without a configured name appear in the menu."""
    return "Web Components" if slug == THEME else slug
