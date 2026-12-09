# Dev-only alias for the collector component.
#
# The collector service belongs to the AI-Signal codebase; the OSS branch never
# carries its sources. A full dev build checks out one branch (oss/main) for
# every component, so without this file the collector step fails on
# "lstat ops/collector: no such file or directory".
#
# Pin the collector image that the dev environment currently runs, so a full
# build succeeds and any release keeps collector exactly as it is. To update
# collector, rebuild it from its own branch (component-scoped build) and bump
# this digest.
FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/collector@sha256:b53e3a4a6dc3d7cbb055b30acb622a7cf37f9865066964509e4a0da91430f8d1
