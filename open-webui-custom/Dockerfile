# Open WebUI without its branding. Rebuild after pulling a new upstream image:
#   docker pull ghcr.io/open-webui/open-webui:main
#   docker build -t local-ai-webui D:\AI\open-webui-custom
# then recreate the container (command in the stack plan).
FROM ghcr.io/open-webui/open-webui:main

ARG BRAND_NAME="Local AI"
ENV BRAND_NAME=${BRAND_NAME}

COPY rebrand.py /tmp/rebrand.py
RUN python3 /tmp/rebrand.py && rm /tmp/rebrand.py
