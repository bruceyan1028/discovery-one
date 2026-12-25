ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim
WORKDIR /srv/discovery-one
ENV PYTHONMALLOC=malloc MALLOC_ARENA_MAX=1 MALLOC_TRIM_THRESHOLD_=131072 \
    D1_DELIVERY_DIR=/srv/discovery-one/private-delivery
COPY pyproject.toml README.md ./
COPY app ./app
RUN python -m pip install --no-cache-dir . && useradd --create-home discovery \
    && install -d -m 0700 -o discovery data private-delivery site
COPY sql ./sql
COPY seeds ./seeds
COPY site ./site-src
COPY --chown=discovery:discovery site ./site
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/
USER discovery
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["python", "-m", "app.cli", "serve-api", "--host", "0.0.0.0", "--port", "8080"]
