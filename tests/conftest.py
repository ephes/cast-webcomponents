import json

import pytest
from cast import devdata
from cast.models import Audio, ChapterMark, Contributor, EpisodeContributor
from wagtail.models import Site


@pytest.fixture
def podcast(db):
    """A podcast in this theme, with one episode that has audio, a chapter and a transcript."""
    site = Site.objects.get(is_default_site=True)
    user = devdata.create_user(name="mara")
    podcast = devdata.create_podcast(owner=user, site=site)
    podcast.template_base_dir = "webcomponents"
    podcast.description = "<p>About the <b>show</b></p>"
    podcast.save()
    audio = Audio(user=user, title="Test audio", mp3=devdata.create_mp3_file())
    audio.save(duration=False, cache_file_sizes=False)
    ChapterMark.objects.create(audio=audio, start="00:00:10", title="Second chapter")
    segments = [
        {"start": "00:00:01.000", "start_ms": 1000, "end_ms": 3000, "speaker": "Mara", "text": "Hello."},
        {"start": "00:00:03.000", "start_ms": 3000, "end_ms": 5000, "speaker": "Mara", "text": "Welcome."},
        {"start": "00:00:05.000", "start_ms": 5000, "end_ms": 7000, "speaker": "Tobias", "text": "Hi."},
    ]
    devdata.create_transcript(audio=audio, podlove={"transcripts": segments})
    body = devdata.add_audio_to_body(body=devdata.create_python_body(), audio=audio)
    episode = devdata.create_episode(blog=podcast, body=json.dumps(body), podcast_audio=audio)
    # Transcripts name only the people listed at the episode.
    for name in ("Mara", "Tobias"):
        contributor = Contributor.objects.create(slug=name.lower(), display_name=name, default_role="host")
        EpisodeContributor.objects.create(episode=episode, contributor=contributor, role="host")
    return podcast, episode, audio


@pytest.fixture
def written_post(podcast):
    """A post with a picture and a gallery in the same podcast."""
    blog, _episode, _audio = podcast
    body = devdata.add_image_to_body(body=devdata.create_python_body())
    body = devdata.add_gallery_to_body(body=body, gallery=devdata.create_gallery(images=[devdata.create_image()]))
    return devdata.create_post(blog=blog, body=json.dumps(body), num=7)


@pytest.fixture(scope="session")
def browsers():
    """The engines the tests ask, started once. One that is not installed is an error: ``just install`` gets it."""
    from playwright.sync_api import sync_playwright  # the other tests run without it

    with sync_playwright() as playwright:
        started = {}

        def start(name):
            if name not in started:
                started[name] = getattr(playwright, name).launch()
            return started[name]

        yield start
        for browser in started.values():
            browser.close()
