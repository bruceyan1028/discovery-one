FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:d22bfe49aa91f5597b00af78660e6ccc5b0a160fc26e58441d8541a27defadde

# Bake the workbench at its final path so the entrypoint does not need to
# copy it into /srv/discovery-one/site at runtime (the container root is
# read-only; only /tmp is writable).
COPY site /srv/discovery-one/site
