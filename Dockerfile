FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:d22bfe49aa91f5597b00af78660e6ccc5b0a160fc26e58441d8541a27defadde

# Keep the workbench's request threads and quote workers from retaining
# separate glibc heaps after a large Pages export.
ENV MALLOC_ARENA_MAX=2

# Dev build: start from the image that already carries the Python dependency
# tree (pyproject has not changed since it was built) and replace the sources
# and the baked workbench. This keeps every dev build to a couple of minutes
# at the CodeArts builder's ~10-20kB/s registry speed. When pyproject changes,
# rebuild the base image once and bump the digest here and in ops/api/Dockerfile.
COPY pyproject.toml README.md ./
COPY app ./app
COPY sql ./sql
COPY seeds ./seeds
COPY site ./site-src
COPY site ./site
# docker-entrypoint.sh is unchanged since the base image was built; keep the
# executable one already installed there instead of re-copying it as root.
