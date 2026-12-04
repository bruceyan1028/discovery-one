ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DISCOVERY_ROOT=/srv/discovery-lite

WORKDIR /srv/discovery-lite

# System packages kept minimal: lxml wheels are used, no compiler needed.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY app ./app
COPY sql ./sql
COPY seeds ./seeds
# Prebuilt Safelight workbench (make web-app); the entrypoint seeds it into the site volume.
COPY site ./site-src
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

RUN pip install --upgrade pip \
    && pip install -e .

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && useradd --create-home --uid 10001 discovery \
    && mkdir -p /srv/discovery-lite/data /srv/discovery-lite/site \
    && chown -R discovery:discovery /srv/discovery-lite

USER discovery
EXPOSE 8000 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "-m", "app.cli", "serve-api", "--host", "0.0.0.0", "--port", "8080"]
