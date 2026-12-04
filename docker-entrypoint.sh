#!/bin/sh
# A named volume over /srv/discovery-lite/site hides the baked workbench, so
# seed it once on first start and leave later runs alone.
set -e

if [ -d /srv/discovery-lite/site-src/app ] && [ ! -d /srv/discovery-lite/site/app ]; then
  mkdir -p /srv/discovery-lite/site
  cp -R /srv/discovery-lite/site-src/app /srv/discovery-lite/site/app
fi

exec "$@"
