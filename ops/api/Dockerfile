# The api component runs the same Discovery One image as the workbench.
# Pinning the base to the image built by the discovery-one component keeps
# the api build to a fast intra-SWR pull instead of re-downloading every
# Python dependency (the CodeArts builder cannot finish that in the 1h
# pipeline budget). Bump this digest together with the OSS branch.
FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:7875f6b06021506b1eec2e1acaa9a0262484d3c694f9d9af966eadec00ed8607
