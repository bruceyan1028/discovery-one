#!/bin/sh
# A named volume over /srv/discovery-one/site hides the baked workbench, so
# seed it once on first start and leave later runs alone.
set -e

if [ -d /srv/discovery-one/site-src/app ] && [ ! -d /srv/discovery-one/site/app ]; then
  mkdir -p /srv/discovery-one/site
  cp -R /srv/discovery-one/site-src/app /srv/discovery-one/site/app
fi

exec "$@"
