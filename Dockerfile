FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:d22bfe49aa91f5597b00af78660e6ccc5b0a160fc26e58441d8541a27defadde

# Delta build for the dev branch: the base image already carries the Python
# dependency tree (pyproject is unchanged since it was built), so only the
# application sources and the workbench need to be replaced. This keeps the
# build to a couple of minutes instead of re-downloading every wheel at
# ~10-20kB/s in the CodeArts builder.
COPY pyproject.toml README.md ./
COPY app ./app
COPY sql ./sql
COPY seeds ./seeds
COPY site ./site-src
COPY site ./site
# docker-entrypoint.sh is unchanged since the base image was built; keep the
# executable one already installed there instead of re-copying it as root.
