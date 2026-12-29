# Development of cast-webcomponents. There is no build step: the files in cast_webcomponents/static are the source.

default:
    @just --list

# Install the Python dependencies, and the engines of Chrome and Safari for the tests
install:
    uv sync
    uv run playwright install chromium webkit

# Lint the Python code
lint:
    uv run ruff check .
    uv run ruff format --check .

# Run the tests
test:
    uv run pytest

# Regenerate the German catalog (django.po) and compile django.mo; commit both (needs GNU gettext)
messages:
    uv run python scripts/messages.py

# Fail if the committed catalog no longer matches the sources
check-messages:
    uv run python scripts/messages.py --check

# All checks
check: lint check-messages test

# Create the example database and fill it with a synthetic podcast (needs ffmpeg)
example-seed:
    uv run python manage.py migrate
    uv run python manage.py seed_demo

# Run the example site at http://localhost:8000/ground-loop/
example-run:
    uv run python manage.py runserver
