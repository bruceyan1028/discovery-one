# The api component runs the same Discovery One image as the workbench.
# Pinning the base to the image built by the discovery-one component keeps
# the api build to a fast intra-SWR pull instead of re-downloading every
# Python dependency (the CodeArts builder cannot finish that in the 1h
# pipeline budget). Bump this digest together with the OSS branch.
FROM modelbest-kt8zv1.swr-pro.myhuaweicloud.com/share-dev/discovery-one/discovery-one@sha256:f4677ad6adfb89194eaaaffc5c5b622c157ec06fe7a227ab9cffb3383a3bfb48
