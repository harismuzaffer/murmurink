# Murmurink on a server. Built from the folder that deploy/ship.sh uploads, models included.
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY models ./models
COPY web ./web
COPY murmurink ./murmurink
ENV PYTHONUNBUFFERED=1
USER 1000:1000
ENTRYPOINT [".venv/bin/python", "-m", "murmurink"]
