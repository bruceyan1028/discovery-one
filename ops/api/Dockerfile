# The api component runs the same Discovery One image as the workbench.
# Pinning the base to the image built by the discovery-one component keeps
# the api build to a fast intra-SWR pull instead of re-downloading every
# Python dependency (the CodeArts builder cannot finish that in the 1h
# pipeline budget). Bump this digest together with the OSS branch.
FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:9b6e994ff578d90d602109ef610db56aaa700ffac089445018f5d68d9ec7fe3a
