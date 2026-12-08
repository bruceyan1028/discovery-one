ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    DISCOVERY_ROOT=/srv/discovery-one

WORKDIR /srv/discovery-one

# System packages kept minimal: lxml wheels are used, no compiler needed.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY app ./app
COPY sql ./sql
COPY seeds ./seeds
# Prebuilt Discovery One workbench (make web-app); the entrypoint seeds it into the site volume.
COPY site ./site-src
# Also bake the workbench at its served path: the container root is read-only
# and only /tmp is writable, so the entrypoint's runtime copy would fail.
COPY site ./site
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

# The CodeArts builder reaches public PyPI at ~20kB/s; use the regional
# mirror and fall back to pypi.org when a package is not mirrored.
ARG PIP_INDEX_URL=https://repo.huaweicloud.com/repository/pypi/simple

RUN pip install --upgrade pip --index-url "${PIP_INDEX_URL}" --timeout 120 --retries 5 \
    && pip install --prefer-binary --timeout 120 --retries 5 \
       --index-url "${PIP_INDEX_URL}" --extra-index-url https://pypi.org/simple -e .

RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && useradd --create-home --uid 10001 discovery \
    && mkdir -p /srv/discovery-one/data /srv/discovery-one/site \
    && chown -R discovery:discovery /srv/discovery-one

USER discovery
EXPOSE 8080

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "-m", "app.cli", "serve-api", "--host", "0.0.0.0", "--port", "8080"]
