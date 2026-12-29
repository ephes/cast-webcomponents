# Web Components Theme for Django-Cast

`cast-webcomponents` is a theme for [`django-cast`](https://github.com/ephes/django-cast).
Django renders finished pages, and custom elements of the browser bring them to
life. There is no JavaScript framework, no build step and no Node.js: the files
in `cast_webcomponents/static/` are the source.

What you get:

- **Pages**: post list, posts, podcast episodes, transcripts, the subscribe and
  feed page, the newsletter pages, the theme chooser and the error pages.
- **A look of its own**: every page is an official form that the server has
  filled in. See [Design](#design).
- **Elements you can take with you**: player, gallery, stamp and timeline work
  on any page, with or without Django. See [The elements](#the-elements).
- **Works without JavaScript**: reading, searching, filtering, paging,
  commenting, choosing a theme and listening (with the browser's own player).
- **Search and filters** update the list while you type. Every filter is a link,
  so each state has an address of its own.
- **A player that keeps running** while you move through the site. It has
  chapters, playback speed, a saved position per episode, media keys, and links
  that start at a time (`?t=754`). Chapters and transcript lines jump to their
  place in the recording. If an audio file cannot be loaded, the player takes the
  next format, and says so when none is left.
- **Transcripts** are loaded when you open them. The page merges the short
  segments of a speaker into paragraphs.
- **Galleries** open on the whole screen, with arrow keys, swipes and captions.
- **Comments** with replies; your own can be changed and deleted if the site
  allows it (`CAST_COMMENTS_ALLOW_AUTHOR_EDITS`).
- **Light and dark**, following the system or the reader's choice. The choice is
  shared with other themes that store it under `cast-theme`.
- **English and German**. Other languages show English texts.
- Nothing comes from another site: the fonts are part of the package.

## Installation

`cast-webcomponents` needs django-cast 0.2.71 or newer. Neither is on PyPI yet:

```shell
pip install \
  "django-cast @ git+https://github.com/ephes/django-cast.git@develop" \
  "cast-webcomponents @ git+https://github.com/ephes/cast-webcomponents.git"
```

Add the app:

```python
INSTALLED_APPS = [
    ...
    "cast_webcomponents.apps.CastWebcomponentsConfig",
]
```

Choose the theme `webcomponents` in the Wagtail admin, for the whole site
(`Settings > Template base directory`) or for one blog or podcast. To look at it
first, add `?theme=webcomponents` to the address of a blog; with JavaScript the
preview stays on while you follow links.

The theme sets no inline scripts and needs no `unsafe-eval`, so a
Content-Security-Policy with `script-src 'self'` is enough.

If your media files are on another host, such as a CDN, include
`cast.picture_urls` of django-cast in your URLs. The theme then takes the
picture a post begins with, and the posters of its videos, from the site itself:
small copies that phones show sooner. Without these URLs the pictures come from
the storage.

## Changing the theme in a site

Put a template with the same name into your project's
`templates/cast/webcomponents/` directory and extend the original:

```html+django
{% extends "cast/webcomponents/base.html" %}

{% block footer_links %}<a href="/imprint/">Imprint</a>{% endblock %}
```

Blocks of `base.html`: `title`, `meta` (with `description` in it), `css`, `icon`, `headerscript`,
`additionalheaders`, `bodystart`, `navigation`, `nav_links`, `messages`,
`before_main`, `content`, `footer`, `footer_links`, `modal`, `javascript`,
`template_script`, and `sheet` for the kind of page. The list has `hero_title`,
`hero_tagline`, `feeds` and `filters`; posts have `social_meta` and
`after_post`, and `post_body.html`, which has to be extended by itself, has
`episode_contributors` and `detail_link`; the subscribe page has
`podlove_subscribe_button`.

Content with headings of its own, such as webmentions, fits into the outline of
the page with a filter. Its headings then begin one level below the given one:

```django
{% load cast_webcomponents %}
{% filter cast_webcomponents_headings:2 %}{% show_webmentions page.full_url %}{% endfilter %}
```

Three rules keep the page changes working:

- A page has one `<div class="sheet …">` directly inside `<cast-pages>`. Page
  changes swap exactly that. A page without it opens the ordinary way.
- Scripts in the page's `<body>` outside of `<cast-pages>` run once, not on every
  page change. Listen to the event `cast-page` if you need to know about changes.
- Links with `data-reload`, `download` or a `target` open the ordinary way.

## The elements

Each file in `cast_webcomponents/static/cast_webcomponents/elements/` is an
ES module without imports that defines its elements. It needs nothing else from
the theme.

| Element | What it does |
| --- | --- |
| `<cast-player>` | Player for one recording. The `<audio>` inside it names the files. |
| `<cast-dock>` | Bar at the bottom of the window with whatever is playing (`player.js`). |
| `<cast-timeline for="KEY">` | Links with `?t=75` jump to their place in the player with that `key`. |
| `<cast-gallery>` | Links to pictures open on the whole screen. |
| `<cast-stamp office="…">` | A date, or another short text, as a stamp. |

The player of an episode, on a page of yours:

```html
<script type="module" src="https://example.com/static/cast_webcomponents/elements/player.js"></script>
<cast-player heading="Python 3.8" show="Python Podcast" href="https://example.com/show/python-3-8/" seconds="4763">
  <audio controls preload="none" src="https://example.com/media/python-3-8.mp3"></audio>
</cast-player>
```

Every episode page has this code, filled in, under "Tear out this field". For
pages on other sites the server has to send `Access-Control-Allow-Origin` with
the static files, as WhiteNoise does. A page with a Content-Security-Policy of
its own has to allow the address for scripts, styles, fonts and media.

The elements keep their style in a shadow root: the CSS of the page does not
reach in, and theirs does not leak out. These custom properties do reach in:

```css
cast-player {
  --cast-paper: #fff;        /* background */
  --cast-ink: #333;          /* captions, rules and buttons */
  --cast-entry: #000;        /* what is filled in */
  --cast-blank: #eee;        /* fields that wait for the reader */
  --cast-stamp: #c00;        /* mistakes, and the stamp */
  --cast-label-font: system-ui;
  --cast-entry-font: Georgia;
}
cast-player::part(play) { width: 6rem }
```

`cast-player` has the methods `play(seconds)`, `pause()`, `toggle()` and
`moveTo(seconds)`, and shows its state in the attribute `state`: `idle`,
`loading`, `playing`, `paused` or `error`. The attributes are described at the
top of each file.

In the theme Django writes the shadow roots into the page (declarative shadow
DOM), so a player is in its place at the first paint, before any script has run.
Elsewhere the element creates the same markup itself.

## Development

```shell
just install        # uv sync, and the engines of Chrome and Safari for the tests
just check          # lint, translations, tests
just example-seed   # example podcast with synthetic content (needs ffmpeg)
just example-run    # http://localhost:8000/ground-loop/
just messages       # update the German catalog (needs GNU gettext)
```

## Design

Every page is a printed form that the server has filled in. A form is made of
fields, and a page of this theme is made of elements.

- **Fields:** title, date, duration, people, player, search and comment are
  fields that share their rules, with a small caption in the corner. There are
  no cards, shadows or round corners.
- **Two voices:** the form prints its captions, rules and buttons in green, in a
  condensed sans. What the server wrote is set in a light slab serif in
  blue-black.
- **Paper:** each kind of page has a colour of its own, as the copies of a
  carbon form do: lists yellow, posts green, episodes pink, transcripts blue,
  the subscribe page orange. The dark mode is the carbon paper between them.
- **White is yours:** only fields that wait for the reader are white, and
  choices are boxes with a pen cross.
- **The stamp:** the date of a post is stamped in red. Nothing else is red
  except mistakes.
- **The perforation:** a dashed line marks the field that can be torn out: the
  player. The bar that keeps playing at the bottom is such a coupon.
- **Two columns of text:** on wide screens headings stand in the margin beside
  their text. On a phone the fields stack up.

Colours, fonts and measures are custom properties at the top of `theme.css`; a
site can override them in a stylesheet of its own in the `css` block.

## License

BSD-3-Clause, see [LICENSE](LICENSE). The fonts are distributed under the
SIL Open Font License (`cast_webcomponents/static/cast_webcomponents/fonts/OFL.txt`): they are
renamed subsets of Computer Modern Unicode, Donald Knuth's Concrete and its
condensed sans.
