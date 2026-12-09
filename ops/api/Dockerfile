# The api component runs the same Discovery One image as the workbench.
# Pinning the base to the image built by the discovery-one component keeps
# the api build to a fast intra-SWR pull instead of re-downloading every
# Python dependency (the CodeArts builder cannot finish that in the 1h
# pipeline budget). Bump this digest together with the OSS branch.
FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:38fd82462b1d95fea42138df0e5158c50585bfcea2f8b7fad196c1e952ed1746
