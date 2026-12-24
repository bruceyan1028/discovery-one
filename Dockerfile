FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:d22bfe49aa91f5597b00af78660e6ccc5b0a160fc26e58441d8541a27defadde

# Reuse a single heap for the short-lived HTML trees and large multilingual
# snapshots. Let glibc return large free spans after each public export.
ENV PYTHONMALLOC=malloc MALLOC_ARENA_MAX=1 MALLOC_TRIM_THRESHOLD_=131072

# Only install the two new runtime dependencies on the existing workbench layer.
USER root
RUN python -m pip install --no-cache-dir --prefer-binary --retries 3 --timeout 90 \
    --index-url https://repo.huaweicloud.com/repository/pypi/simple \
    langgraph==1.3.6 langsmith==0.18.3 \
    && python -c "from langgraph.graph import StateGraph; from langsmith import Client, tracing_context"
RUN install -d -m 0700 -o discovery /srv/discovery-one/private-delivery
ENV D1_DELIVERY_DIR=/srv/discovery-one/private-delivery
USER discovery
COPY pyproject.toml README.md ./
COPY app ./app
COPY sql ./sql
COPY seeds ./seeds
COPY site ./site-src
COPY site ./site
# docker-entrypoint.sh is unchanged since the base image was built; keep the
# executable one already installed there instead of re-copying it as root.
