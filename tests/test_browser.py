"""What the scripts do, asked in the engines of Chrome and Safari."""

import io
import json
import re
import time
import wave
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from cast import devdata
from cast.models import Audio, ChapterMark
from django.core.cache import cache
from django.core.files.base import ContentFile
from django_comments.forms import CommentSecurityForm
from django_comments.signals import comment_will_be_posted
from playwright.sync_api import expect

from .website import serve

LENGTH = 600
DECK = "globalThis[Symbol.for('cast.deck')]"
PLAYER = "main .player cast-player"
ACTIVE = "() => { const e = document.activeElement; return e.id || e.localName }"


def silence(seconds):
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setparams((1, 1, 8000, 0, "NONE", ""))
        sound.writeframes(b"\x80" * 8000 * seconds)
    return ContentFile(file.getvalue(), "silence.wav")


def silent_mp3(seconds):
    """Empty frames of 26 milliseconds, 16 kB for a second."""
    return ContentFile(bytes.fromhex("fffb9000").ljust(417, b"\0") * (seconds * 44100 // 1152), "silence.mp3")


@pytest.fixture
def site(podcast, settings):
    """A podcast with two long episodes and enough posts for two pages of a list."""
    cache.clear()  # it counts the comments from a connection
    settings.POST_LIST_PAGINATION = settings.CAST_POST_LIST_PAGINATION = 5
    blog, episode, audio = podcast
    blog.comments_enabled = True
    blog.save()
    other = Audio(user=audio.user, title="Other audio")
    for recording in (audio, other):
        recording.mp3 = silence(LENGTH)
        recording.duration = timedelta(seconds=LENGTH)
        recording.save(duration=False, cache_file_sizes=False)
    ChapterMark.objects.create(audio=audio, start="00:05:00", title="Third chapter")
    second = devdata.create_episode(blog=blog, num=2, podcast_audio=other)
    for number in range(3, 9):
        devdata.create_post(blog=blog, num=number)
    with serve() as website:
        website.list = f"{website.address}{blog.url}?theme=webcomponents"
        website.episode = f"{website.address}{episode.url}?theme=webcomponents"
        website.episode_path = episode.url
        website.other = f"{website.address}{second.url}?theme=webcomponents"
        yield website


@pytest.fixture(params=["chromium", "webkit"])
def page(request, browsers, site):
    context = browsers(request.param).new_context(viewport={"width": 1000, "height": 700}, locale="en-US")
    page = context.new_page()
    page.set_default_timeout(5000)
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    yield page
    context.close()
    assert not page.errors


def play(page):
    page.locator(f"{PLAYER} .play").click()
    running(page)


def running(page):
    """The sound is on, and the player says so."""
    page.wait_for_function(f"{DECK}.state === 'playing' && !{DECK}.audio.paused && {DECK}.audio.readyState > 2")


def position(page):
    return page.evaluate(f"{DECK}.position")


def follow(page, path):
    """Go to another page of the site through a link, as <cast-pages> does it."""
    page.evaluate(
        """path => new Promise(done => {
          document.addEventListener('cast-page', done, { once: true })
          const link = document.createElement('a')
          link.href = path
          document.querySelector('.site-links').append(link)
          link.click()
        }).then(() => null)""",
        path,
    )


# The player


@pytest.mark.parametrize("player", [PLAYER, "cast-dock"])
def test_drag_the_slider_and_hold_it(page, site, player):
    page.goto(site.episode)
    play(page)
    box = page.locator(f"{player} [data-seek]").bounding_box()
    middle = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 8, middle)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, middle, steps=5)
    # The recording goes on and tells its time meanwhile.
    page.wait_for_timeout(900)
    assert page.locator(f"{player} [data-time]").text_content().startswith(("4:", "5:"))
    page.mouse.up()
    page.wait_for_function(f"{DECK}.position > 200")
    assert abs(position(page) - LENGTH / 2) < 30
    running(page)
    # The slider follows the recording again.
    before = page.locator(f"{player} [data-time]").text_content()
    expect(page.locator(f"{player} [data-time]")).not_to_have_text(before)


def test_drag_the_slider_back_to_where_it_was(page, site):
    page.goto(site.episode)
    play(page)
    box = page.locator(f"{PLAYER} [data-seek]").bounding_box()
    middle = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 8, middle)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, middle, steps=3)
    page.mouse.move(box["x"] + 1, middle, steps=3)
    page.mouse.up()
    page.evaluate(f"{DECK}.seek(100)")
    expect(page.locator(f"{PLAYER} [data-time]")).to_have_text(re.compile("1:4[1-9]"))


def test_chapters_of_a_running_recording(page, site):
    page.goto(site.episode)
    play(page)
    page.locator(".chapters summary").click()
    for title, start in (("Third chapter", 300), ("Second chapter", 10)):
        page.get_by_role("link", name=title).click()
        page.wait_for_timeout(700)
        running(page)
        assert start <= position(page) < start + 5
        assert page.locator(PLAYER).get_attribute("state") == "playing"


def test_play_while_playing(page, site):
    page.goto(site.episode)
    play(page)
    page.locator(PLAYER).evaluate("player => player.play()")
    page.wait_for_timeout(400)
    assert page.locator(PLAYER).get_attribute("state") == "playing"
    page.locator(f"{PLAYER} .play").click()
    expect(page.locator(PLAYER)).to_have_attribute("state", "paused")


def test_link_to_a_place_in_the_running_episode(page, site):
    page.goto(site.episode)
    play(page)
    follow(page, f"{site.episode_path}?t=240")
    page.wait_for_function(f"{DECK}.position >= 240")
    assert position(page) < 245
    running(page)
    # Coming back to the page is not a wish to hear that place again.
    page.evaluate(f"{DECK}.seek(400)")
    follow(page, site.list)
    page.go_back()
    page.wait_for_selector(PLAYER)
    assert position(page) >= 400
    # Neither if the page has to be fetched again.
    follow(page, f"{site.list}&o=visible_date")
    page.reload()
    page.wait_for_function("!!customElements.get('cast-player')")
    page.locator(f".entry:has(a[href*='{site.episode_path}']) .play").click()
    running(page)
    page.evaluate(f"{DECK}.seek(500)")
    page.go_back()
    page.wait_for_selector(PLAYER)
    assert position(page) >= 500


def test_going_back_to_a_place_that_was_not_played(page, site):
    # The oldest first, so the episode is on the first page.
    podcast = f"{site.list}&o=visible_date"
    page.goto(podcast)
    follow(page, f"{site.episode_path}?t=81")
    expect(page.locator(f"{PLAYER} [data-time]")).to_have_text("1:21")
    follow(page, podcast)
    page.locator(f".entry:has(a[href*='{site.episode_path}']) .play").click()
    running(page)
    page.evaluate(f"{DECK}.seek(154)")
    page.go_back()
    page.wait_for_selector(PLAYER)
    assert 154 <= position(page) < 160
    running(page)
    # A link that is followed now is still a wish to hear that place.
    follow(page, f"{site.episode_path}?t=81")
    page.wait_for_function(f"{DECK}.position < 154")
    assert 81 <= position(page) < 86


def test_the_sound_goes_on_with_the_next_page(page, site):
    page.goto(site.episode)
    play(page)
    follow(page, site.list)
    assert page.locator(".entries .entry").count() == 5
    before = position(page)
    page.wait_for_function(f"{DECK}.position > {before}")
    expect(page.locator("cast-dock")).to_be_visible()


MESSAGE = "The audio could not be loaded. Press play to try again."


@pytest.fixture
def files(site):
    """The two files of the episode, in the order in which the player tries them."""
    audio = Audio.objects.get(title="Test audio")
    audio.m4a = silence(LENGTH)
    audio.save(duration=False, cache_file_sizes=False)
    return [Path(audio.m4a.path), Path(audio.mp3.path)]


def damage(path):
    path.write_bytes(b"damaged" * 1000)


def source(page):
    return page.evaluate(f"{DECK}.audio.src.split('/').pop()")


def failed(page):
    """Player and bar say that it did not work, and the button offers another try."""
    for player in (PLAYER, "cast-dock"):
        expect(page.locator(player)).to_have_attribute("state", "error")
        expect(page.locator(f"{player} [role=alert]")).to_have_text(MESSAGE)
        expect(page.locator(f"{player} [role=alert]")).to_be_visible()
        expect(page.locator(f"{player} .play")).to_have_attribute("aria-label", "Play")


# The files come before the page: the database is not at hand any more once the browser runs.
@pytest.mark.parametrize("spoil", [Path.unlink, damage])
def test_the_second_file_steps_in_for_the_first(files, page, site, spoil):
    spoil(files[0])
    page.goto(f"{site.episode}&t=120")
    page.evaluate(f"{DECK}.addEventListener('change', () => {{ window.failed ||= {DECK}.state === 'error' }})")
    play(page)
    assert source(page) == files[1].name
    assert 120 <= position(page) < 125
    assert not page.evaluate("window.failed")
    page.locator(f"{PLAYER} .play").click()
    expect(page.locator(PLAYER)).to_have_attribute("state", "paused")


def test_the_second_file_waits_if_the_listener_has_paused(files, page, site):
    files[0].unlink()
    page.goto(f"{site.episode}&t=120")
    page.locator(PLAYER).evaluate("player => { player.play(); player.pause() }")
    page.wait_for_timeout(800)
    assert page.evaluate(f"[{DECK}.state, {DECK}.audio.paused]") == ["paused", True]
    play(page)
    assert 120 <= position(page) < 125


def test_no_file_can_be_played(files, page, site):
    damage(files[0])
    files[1].unlink()
    page.goto(f"{site.episode}&t=120")
    page.locator(f"{PLAYER} .play").click()
    failed(page)
    files[1].write_bytes(silence(LENGTH).read())
    play(page)
    expect(page.locator(f"{PLAYER} [role=alert]")).to_be_hidden()
    assert 120 <= position(page) < 125


# Safari tells the first one as "waiting", the second one not at all.
@pytest.mark.parametrize("start", [147, 47])
def test_the_line_breaks_while_it_plays(files, page, site, start):
    site.cut = (start + 5) * 8000
    page.clock.install()
    page.goto(f"{site.episode}&t={start}")
    play(page)
    stopped = None
    while stopped != position(page):
        stopped = position(page)
        page.wait_for_timeout(700)
    page.clock.fast_forward(21000)
    failed(page)
    stopped = position(page)
    assert start <= stopped < start + 7
    # The other file is for the beginning only: here the listener decides.
    assert source(page) == files[0].name
    site.cut = None
    play(page)
    assert stopped - 1 <= position(page) < stopped + 5
    assert source(page) == files[0].name


@pytest.fixture
def mp3(site):
    """The file of the episode is an MP3: Safari tells its broken line as the end, and calls that its duration."""
    audio = Audio.objects.get(title="Test audio")
    audio.mp3 = silent_mp3(LENGTH)
    audio.save(duration=False, cache_file_sizes=False)


def kept(page):
    """The remembered place of the recording."""
    return page.evaluate("Number(Object.entries(localStorage).find(([key]) => key.startsWith('cast-position-'))?.[1])")


@pytest.mark.parametrize("jump", [0, 30])
def test_a_broken_line_is_not_the_end(mp3, page, site, jump):
    site.cut, site.silent = 195 * 16000, True
    page.clock.install()
    page.goto(f"{site.episode}&t=190")
    play(page)
    page.evaluate(f"{DECK}.audio.addEventListener('ended', () => {{ window.ended = true }})")
    # Safari tries for a while. Chrome waits longer than the player does.
    page.wait_for_function(f"window.ended || {DECK}.state === 'loading'", timeout=20000)
    if not page.evaluate("window.ended"):
        page.clock.fast_forward(21000)
    failed(page)
    stopped = position(page)
    assert 190 < stopped < 200
    assert abs(kept(page) - stopped) <= 6
    # The slider still knows the whole recording.
    expect(page.locator(f"{PLAYER} [data-duration]")).to_have_text(re.compile("^(9:5|10:0)"))
    site.cut = None
    if jump:
        page.locator(f"{PLAYER} [data-act=forward]").click()
    play(page)
    assert stopped + jump - 1 <= position(page) < stopped + jump + 5


def test_the_end_forgets_the_place(mp3, page, site):
    page.goto(f"{site.episode}&t={LENGTH - 8}")
    play(page)
    assert kept(page) > LENGTH - 20
    expect(page.locator(PLAYER)).to_have_attribute("state", "paused", timeout=15000)
    assert page.evaluate(f"{DECK}.audio.ended")
    page.evaluate("dispatchEvent(new Event('pagehide'))")
    assert page.evaluate("!Object.keys(localStorage).some(key => key.startsWith('cast-position-'))")
    play(page)
    assert position(page) < 5


def test_back_to_the_beginning(page, site):
    page.goto(f"{site.episode}&t=154")
    play(page)
    page.locator(f"{PLAYER} .play").click()
    expect(page.locator(PLAYER)).to_have_attribute("state", "paused")
    assert 154 <= kept(page) < 160
    page.locator(f"{PLAYER} [data-seek]").press("Home")
    expect(page.locator(f"{PLAYER} [data-time]")).to_have_text("0:00")
    page.locator("cast-dock .close").click()
    expect(page.locator("cast-dock")).to_be_hidden()
    expect(page.locator(f"{PLAYER} [data-time]")).to_have_text("0:00")
    page.goto(site.episode)
    expect(page.locator(f"{PLAYER} [data-time]")).to_have_text("0:00")


@pytest.mark.parametrize(("query", "start"), [("", 154), ("&t=", 154), ("&t=0", 0)])
def test_link_to_the_beginning(page, site, query, start):
    page.goto(f"{site.episode}&t=154")
    play(page)
    page.goto(site.episode + query)
    expect(page.locator(f"{PLAYER} [data-time]")).to_have_text(re.compile("^2:3" if start else "^0:00"))
    play(page)
    assert start <= position(page) < start + 6
    # Nothing has been heard yet that would be worth a place of its own.
    page.locator("cast-dock .close").click()
    assert (kept(page) >= 154) is bool(start)


# Pages

HEAD = """() => Object.fromEntries([
  ['canonical', document.querySelectorAll('link[rel=canonical]')],
  ['og:url', document.querySelectorAll('meta[property="og:url"]')],
  ['description', document.querySelectorAll('meta[name=description]')],
].map(([name, found]) => [name, [...found].map(e => e.getAttribute('href') ?? e.content)]))"""


def test_the_head_belongs_to_the_page(page, site):
    page.goto(site.episode)
    episode = page.evaluate(HEAD)
    assert [site.episode_path in url for url in episode["canonical"] + episode["og:url"]] == [True, True]
    page.goto(site.list)
    index = page.evaluate(HEAD)
    follow(page, site.episode)
    assert page.evaluate(HEAD) == episode
    assert page.locator("head meta[name=viewport]").count() == 1
    page.go_back()
    page.wait_for_selector("cast-search")
    assert page.evaluate(HEAD) == index
    # The list alone comes without a head: better no address than the one of another list.
    page.get_by_role("link", name="Next").click()
    page.wait_for_url("**page=2**")
    assert page.evaluate(HEAD)["canonical"] == []


def test_a_slow_page_announces_itself(page, site):
    page.goto(site.list)
    site.delay = 1.5
    page.locator(".entry h2 a").first.click()
    line = "getComputedStyle(document.querySelector('cast-pages'), '::before')"
    page.wait_for_function(f"{line}.content !== 'none' && new DOMMatrix({line}.transform).a > .1")
    page.wait_for_selector(".sheet--post, .sheet--plain, .sheet--episode")
    assert page.evaluate(f"{line}.content") == "none"


def test_the_place_on_the_page_survives_a_reload(page, site):
    page.goto(site.list)
    page.evaluate("scrollTo(0, 900)")
    page.wait_for_function("scrollY === 900")
    page.wait_for_timeout(100)
    follow(page, site.episode)
    page.reload()
    page.wait_for_function("!!customElements.get('cast-pages')")
    page.go_back()
    page.wait_for_selector("cast-search")
    page.wait_for_function("Math.abs(scrollY - 900) < 60")


def test_the_title_in_the_dock_leads_to_the_player_on_the_page(page, site):
    page.goto(site.episode)
    play(page)
    page.locator("#comment-form [name=comment]").fill("What I have begun to write")
    entries = page.evaluate("history.length")
    page.locator("cast-dock .title a").click()
    expect(page.locator(f"{PLAYER} .play")).to_be_in_viewport()
    assert page.evaluate("document.activeElement.matches('main .player cast-player')")
    assert page.locator("#comment-form [name=comment]").input_value() == "What I have begun to write"
    assert page.evaluate("history.length") == entries
    running(page)
    # On any other page it is a link to the page of the episode.
    page.locator(".field--back a").click()
    page.wait_for_selector("cast-search")
    page.locator("cast-dock .title a").click()
    page.wait_for_selector("main .player")


def test_the_title_in_the_dock_counts_more_than_a_page_that_still_loads(page, site):
    page.goto(site.episode)
    play(page)
    site.delay = 1
    page.locator(".field--back a").click()
    expect(page.locator("cast-pages")).to_have_attribute("aria-busy", "true")
    page.locator("cast-dock .title a").click()
    expect(page.locator("cast-pages")).not_to_have_attribute("aria-busy", "true")
    page.wait_for_timeout(1500)
    expect(page.locator("main .player")).to_have_count(1)


# Lists that open over the page


@pytest.mark.parametrize("menu", [".menu--appearance", ".facet"])
def test_a_menu_closes(page, site, menu):
    page.goto(site.list)
    details = page.locator(menu).first
    summary = details.locator("summary")
    summary.click()
    expect(details).to_have_attribute("open", "")
    if menu == ".menu--appearance":
        details.get_by_text("Dark").click()
        expect(details).to_have_attribute("open", "")
    page.keyboard.press("Escape")
    expect(details).not_to_have_attribute("open", "")
    assert page.evaluate("document.activeElement.localName") == "summary"
    summary.click()
    expect(details).to_have_attribute("open", "")
    page.mouse.click(3, 300)
    expect(details).not_to_have_attribute("open", "")


def test_search_on_a_phone_shows_what_it_has_found(page, site):
    page.goto(site.list)
    page.locator("#search").fill("Test")
    button = page.locator(".field--search button")
    button.click()
    page.wait_for_url("**search=Test**")
    # The list is on the screen already.
    expect(page.locator("cast-search")).not_to_have_attribute("aria-busy", "true")
    assert page.evaluate("scrollY") == 0
    page.set_viewport_size({"width": 375, "height": 500})
    button.click()
    page.wait_for_function("document.activeElement.id === 'paging-area'")
    expect(page.locator(".result")).to_be_in_viewport()
    expect(page.locator(".entry h2").first).to_be_in_viewport()


# How the fields lie


def test_the_transcript_keeps_off_the_edge_of_its_field(page, site):
    page.goto(site.episode)
    page.locator(".transcript-field summary").click()
    page.wait_for_selector(".transcript-field .turn")
    left = "selector => document.querySelector(selector).getBoundingClientRect().left"
    assert page.evaluate(left, ".turn") - page.evaluate(left, ".transcript-field") > 10


def test_recordings_and_videos_inside_a_text(page, site, podcast):
    blog, _episode, audio = podcast
    body = devdata.add_audio_to_body(body=devdata.create_python_body(), audio=audio)
    body = devdata.add_video_to_body(body=body, video=devdata.create_video(user=audio.user))
    post = devdata.create_post(blog=blog, body=json.dumps(body), num=20)
    page.route("**/*.mp4", lambda route: route.abort())
    page.goto(f"{site.address}{post.url}?theme=webcomponents")
    boxes = """selector => [...document.querySelectorAll(selector)].map(element => {
      const { top, bottom, width, height } = element.getBoundingClientRect()
      return { top, bottom, width, height }
    })"""
    # The chapters hang on the player.
    [player], [chapters] = page.evaluate(boxes, ".body .player"), page.evaluate(boxes, ".body .chapters")
    assert abs(player["bottom"] - chapters["top"]) < 1
    # The distances between the points of a text are not for them.
    page.locator(".body .chapters summary").click()
    margins = "all => all.map(item => getComputedStyle(item).marginTop)"
    assert set(page.locator(".body :is(.chapters, .downloads) li").evaluate_all(margins)) == {"0px"}
    # A video that is not there yet has the room of a usual one.
    [video] = page.evaluate(boxes, "video")
    assert abs(video["width"] / video["height"] - 16 / 9) < 0.02


# The keyboard goes on where the reader is


def test_focus_on_the_next_page(page, site):
    page.goto(site.list)
    link = page.locator(".entry h2 a").first
    link.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("h1:text('Test')")
    page.wait_for_function("document.activeElement.localName === 'h1'")
    # Back again it is the link the reader had followed.
    page.go_back()
    page.wait_for_function("document.activeElement.matches('.entry h2 a')")
    # A page without a first heading
    page.evaluate(
        """address => {
          const fetched = window.fetch
          window.fetch = async (...args) => {
            const answer = await fetched(...args)
            const html = (await answer.text()).replaceAll('<h1', '<h2').replaceAll('</h1', '</h2')
            const copy = new Response(html, { headers: answer.headers })
            Object.defineProperty(copy, 'url', { value: address })
            return copy
          }
        }""",
        site.episode,
    )
    follow(page, site.episode)
    assert page.evaluate(ACTIVE) == "main"


def test_focus_after_paging(page, site):
    page.goto(site.list)
    page.get_by_role("link", name="Next").focus()
    page.keyboard.press("Enter")
    page.wait_for_url("**page=2**")
    page.wait_for_function("document.activeElement.id === 'paging-area'")


@pytest.mark.parametrize("held", [False, True])
def test_focus_when_others_comment_as_well(page, site, client, held):
    page.goto(site.episode)
    html = client.get(f"{site.episode_path}?theme=webcomponents").content.decode()
    form = html[html.index('<form id="comment-form"') :]
    fields = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', form))
    action = re.search(r'action="([^"]+)"', form)[1]
    assert client.post(action, {**fields, "name": "Mara", "comment": "I was first."}).status_code == 302
    page.locator("#comment-form [name=name]").fill("Priya")
    page.locator("#comment-form [name=comment]").fill("Good episode.")

    def moderate(comment, **kwargs):
        comment.is_public = not held

    comment_will_be_posted.connect(moderate)
    try:
        page.get_by_role("button", name="Send comment").click()
        expect(page.locator(".comment", has_text="I was first.")).to_have_count(1)
    finally:
        comment_will_be_posted.disconnect(moderate)
    expected = "once it is approved" if held else "Good episode."
    page.wait_for_function("text => document.activeElement.textContent.includes(text)", arg=expected)
    assert page.evaluate("document.activeElement.matches('.comment, [role=status]')")


def test_focus_after_comments(page, site):
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(site.episode)

    def send(text):
        count = page.locator(".comment").count()
        page.locator("#comment-form [name=name]").fill("Priya")
        page.locator("#comment-form [name=comment]").fill(text)
        page.get_by_role("button", name="Send comment").click()
        expect(page.locator(".comment")).to_have_count(count + 1)
        return page.locator(".comment", has_text=text).get_attribute("id")

    first, second = send("Good episode."), send("One more thing.")
    page.wait_for_function("id => document.activeElement.id === id", arg=second)
    page.locator(f"#{first}").get_by_role("button", name="Edit").click()
    page.locator(f"#{first} textarea").fill("Very good episode.")
    page.locator(f"#{first}").get_by_role("button", name="Save").click()
    expect(page.locator(f"#{first} .prose")).to_have_text("Very good episode.")
    assert page.evaluate(ACTIVE) == first
    page.locator(f"#{first}").get_by_role("button", name="Delete").click()
    expect(page.locator(".comment")).to_have_count(1)
    assert page.evaluate(ACTIVE) == second
    page.locator(f"#{second}").get_by_role("button", name="Delete").click()
    expect(page.locator(".comment")).to_have_count(0)
    assert page.evaluate(ACTIVE) == "comments-title"


# Comments


def write(page, text):
    page.locator("#comment-form [name=name]").fill("Priya")
    page.locator("#comment-form [name=comment]").fill(text)


def send(page):
    page.get_by_role("button", name="Send comment").click()


def test_go_on_writing_while_a_comment_is_sent(page, site):
    page.goto(site.episode)
    text = page.locator("#comment-form [name=comment]")
    write(page, "Good episode.")
    site.delay = 1
    send(page)
    text.fill("One more")
    expect(page.locator(".comment")).to_have_count(1)
    expect(page.locator(".comment .prose")).to_have_text("Good episode.")
    # The keyboard is still in the text.
    page.keyboard.type(" thing.")
    expect(text).to_have_value("One more thing.")
    expect(page.locator("#comment-form [name=name]")).to_have_value("Priya")
    site.delay = 0
    send(page)
    expect(page.locator(".comment")).to_have_count(2)
    expect(page.locator(".comment .prose").last).to_have_text("One more thing.")
    expect(text).to_have_value("")


def test_answer_while_a_comment_is_sent(page, site):
    page.goto(site.episode)
    write(page, "Good episode.")
    send(page)
    expect(page.locator(".comment")).to_have_count(1)
    write(page, "One more thing.\n\nAnd another.")
    site.delay = 1
    send(page)
    page.get_by_role("button", name="Reply").click()
    expect(page.locator(".comment")).to_have_count(2)
    expect(page.locator("[data-reply-note]")).to_be_visible()
    # What has been sent is not sent again as an answer.
    expect(page.locator("#comment-form [name=comment]")).to_have_value("")
    site.delay = 0
    write(page, "Agreed.")
    send(page)
    expect(page.locator(".comment--depth-1 .prose")).to_have_text("Agreed.")


def grow_old(page, seconds):
    """The comment form as it was signed so many seconds ago."""
    fields = page.locator("#comment-form")
    values = {name: fields.locator(f"[name={name}]").input_value() for name in ("content_type", "object_pk")}
    values["timestamp"] = str(int(time.time()) - seconds)
    values["security_hash"] = CommentSecurityForm.generate_security_hash(None, **values)
    for name, value in values.items():
        fields.locator(f"[name={name}]").evaluate("(field, value) => { field.value = value }", value)


@pytest.mark.parametrize("back", [False, True])
def test_comment_after_hours_on_the_page(page, site, back):
    page.goto(site.episode)
    grow_old(page, 7300)
    write(page, "Good episode.")
    if back:
        follow(page, site.list)
        page.go_back()
        page.wait_for_selector("#comment-form")
    send(page)
    expect(page.locator(".comment .prose")).to_have_text("Good episode.")


def test_comment_after_hours_without_a_connection(page, site):
    page.goto(site.episode)
    grow_old(page, 7300)
    write(page, "Good episode.")
    pages = re.compile(re.escape(site.episode_path))
    page.route(pages, lambda route: route.abort())
    send(page)
    expect(page.locator("[data-form-errors]")).to_be_visible()
    expect(page.locator("#comment-form [name=comment]")).to_have_value("Good episode.")
    page.unroute(pages)
    send(page)
    expect(page.locator(".comment .prose")).to_have_text("Good episode.")


def comment_on(page, text):
    """A comment of the reader's own, with the form empty again."""
    write(page, text)
    send(page)
    comment = page.locator(".comment", has=page.locator(".prose", has_text=text))
    expect(comment).to_have_count(1)
    return page.locator(f"#{comment.get_attribute('id')}")


def edit(comment, text):
    comment.get_by_role("button", name="Edit").click()
    comment.locator("textarea").fill(text)


def save(comment):
    comment.get_by_role("button", name="Save").click()


@contextmanager
def held(page, pattern, answer=None):
    """The requests to these addresses wait until the end of the block, and this waits for their answers.

    With ``answer`` it waits for that one, which the script asks for next.
    """
    routes = []
    page.route(pattern, routes.append)
    yield
    for route in routes:
        with page.expect_response(answer or route.request.url):
            route.continue_()
    page.unroute(pattern)
    assert routes


@pytest.mark.parametrize("action", ["edit", "delete"])
def test_a_change_is_answered_on_the_next_page(page, site, action):
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto(site.episode)
    comment = comment_on(page, "Good episode.")
    target = page.locator("#comment-form [name=object_pk]").input_value()
    write(page, "For this episode")
    with held(page, f"**/comments/{action}/**", answer=re.compile("/test-podcast/")):
        if action == "edit":
            edit(comment, "Very good episode.")
            save(comment)
        else:
            comment.get_by_role("button", name="Delete").click()
        follow(page, site.other)
        expect(page.locator("#comment-form [name=object_pk]")).not_to_have_value(target)
        write(page, "For the other episode")
    # The keyboard stays with the reader.
    page.keyboard.type(".")
    expect(page.locator("#comment-form [name=comment]")).to_have_value("For the other episode.")
    page.go_back()
    expect(page.locator("#comment-form [name=object_pk]")).to_have_value(target)
    expect(page.locator("#comment-form [name=comment]")).to_have_value("For this episode")
    expect(page.locator(".comment .prose")).to_have_text(["Very good episode."] if action == "edit" else [])
    # It still works, and the comment belongs here.
    send(page)
    expect(page.locator(".comment .prose").last).to_have_text("For this episode")
    page.go_forward()
    expect(page.locator("#comment-form [name=comment]")).to_have_value("For the other episode.")
    expect(page.locator(".comment")).to_have_count(0)


def test_go_on_writing_while_a_change_is_saved(page, site):
    page.goto(site.episode)
    comment = comment_on(page, "Good episode.")
    edit(comment, "Very good episode.")
    with held(page, "**/comments/edit/**"):
        save(comment)
        comment.locator("textarea").fill("Very good episode. And")
        expect(comment.get_by_role("button", name="Save")).to_be_disabled()
    expect(comment.locator(".prose")).to_have_text("Very good episode.")
    page.keyboard.type(" long.")
    expect(comment.locator("textarea")).to_have_value("Very good episode. And long.")
    save(comment)
    expect(comment.locator(".prose")).to_have_text("Very good episode. And long.")
    expect(comment.locator("textarea")).to_be_hidden()


def test_a_change_stays_while_another_comment_is_sent(page, site):
    page.goto(site.episode)
    comment = comment_on(page, "Good episode.")
    edit(comment, "Very good")
    write(page, "One more thing.")
    with held(page, "**/comments/post/**"):
        send(page)
        comment.locator("textarea").focus()
    expect(page.locator(".comment")).to_have_count(2)
    page.keyboard.press("End")
    page.keyboard.type(" episode.")
    expect(comment.locator("textarea")).to_have_value("Very good episode.")
    save(comment)
    expect(comment.locator(".prose")).to_have_text("Very good episode.")


def test_a_change_is_saved_while_another_comment_is_sent(page, site):
    page.goto(site.episode)
    comment = comment_on(page, "Good episode.")
    edit(comment, "Very good episode.")
    write(page, "One more thing.")
    with held(page, "**/comments/post/**"):
        send(page)
        save(comment)
        expect(comment.locator(".prose")).to_have_text("Very good episode.")
        page.locator("#comment-form [name=comment]").fill("And another.")
    expect(page.locator(".comment .prose")).to_have_text(["Very good episode.", "One more thing."])
    expect(page.locator("#comment-form [name=comment]")).to_have_value("And another.")
