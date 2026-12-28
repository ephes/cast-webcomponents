# htmx Theme for Django-Cast

`cast-htmx` is a theme for [`django-cast`](https://github.com/ephes/django-cast).
Django renders finished pages, [htmx](https://htmx.org) fetches and swaps parts
of them. There is no JavaScript framework, no build step and no Node.js: the
files in `cast_htmx/static/` are the source.

What you get:

- **Pages**: post list, posts, podcast episodes, transcripts, the subscribe and
  feed page, the newsletter pages, the theme chooser and the error pages.
- **A look of its own**: every page is an official form that the server has
  filled in. See [Design](#design).
- **Works without JavaScript**: reading, searching, filtering, paging,
  commenting, choosing a theme and listening (with the browser's own player).
- **Search and filters** update the list while you type. Every filter is a link,
  so each state has an address of its own.
- **A player that keeps running** while you move through the site. It has
  chapters, playback speed, a saved position per episode, media keys, and links
  that start at a time (`?t=754`). Chapters and transcript lines jump to their
  place in the recording.
- **Transcripts** are loaded when you open them. The page merges the short
  segments of a speaker into paragraphs.
- **Galleries** open in a dialog that fetches one picture at a time.
- **Comments** with replies; your own can be changed and deleted if the site
  allows it (`CAST_COMMENTS_ALLOW_AUTHOR_EDITS`).
- **Light and dark**, following the system or the reader's choice. The choice is
  shared with other themes that store it under `cast-theme`.
- **English and German**. Other languages show English texts.
- Nothing comes from another site: htmx and the fonts are part of the package.

## Installation

`cast-htmx` needs django-cast 0.2.71 or newer. Neither is on PyPI yet:

```shell
pip install \
  "django-cast @ git+https://github.com/ephes/django-cast.git@develop" \
  "cast-htmx @ git+https://github.com/ephes/cast-htmx.git"
```

Add the app:

```python
INSTALLED_APPS = [
    ...
    "cast_htmx.apps.CastHtmxConfig",
]
```

Choose the theme `htmx` in the Wagtail admin, for the whole site
(`Settings > Template base directory`) or for one blog or podcast. To look at it
first, add `?theme=htmx` to the address of a blog; with JavaScript the preview
stays on while you follow links.

The theme sets no inline scripts and needs no `unsafe-eval`, so a
Content-Security-Policy with `script-src 'self'` is enough.

## Changing the theme in a site

Put a template with the same name into your project's
`templates/cast/htmx/` directory and extend the original:

```html+django
{% extends "cast/htmx/base.html" %}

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

Three rules keep the page changes working:

- A page has one `<div class="sheet …">` inside `#content`. htmx swaps exactly
  that. A page without it opens the ordinary way.
- Scripts in the page's `<body>` outside of `#content` run once, not on every
  page change. Listen to `htmx:afterSettle` if you need to know about changes.
- Forms and links inherit the attributes of `<body>`. Set
  `data-hx-boost="false"` for those that should load a whole page.

## Development

```shell
just install        # uv sync
just check          # lint, translations, tests
just example-seed   # example podcast with synthetic content (needs ffmpeg)
just example-run    # http://localhost:8000/ground-loop/
just messages       # update the German catalog (needs GNU gettext)
```

To update htmx, replace `cast_htmx/static/cast_htmx/htmx-<version>.min.js` with
the file `dist/htmx.min.js` of the npm package and change the name in
`base.html`.

## Design

Every page is a printed form that the server has filled in. Hypertext and forms
carry everything, so the pages look like it.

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
- **Two columns of text:** on wide screens headings stand in the margin beside
  their text. On a phone the fields stack up.

Colours, fonts and measures are custom properties at the top of `theme.css`; a
site can override them in a stylesheet of its own in the `css` block.

## License

BSD-3-Clause, see [LICENSE](LICENSE). htmx is distributed under the Zero-Clause
BSD license (`cast_htmx/static/cast_htmx/htmx-LICENSE.txt`), the fonts under the
SIL Open Font License (`cast_htmx/static/cast_htmx/fonts/OFL.txt`): they are
renamed subsets of Computer Modern Unicode, Donald Knuth's Concrete and its
condensed sans.
