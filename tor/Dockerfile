# Tor client: the stack's only route to the internet.
#   9050  SOCKS5 (SearXNG, research agent; use socks5h:// so DNS lookups go through Tor too)
#   8118  HTTP CONNECT tunnel (Open WebUI page fetches; https only)
FROM alpine:3.21
RUN apk add --no-cache tor curl
COPY torrc /etc/tor/torrc
USER tor
# Healthy once traffic really leaves through Tor (checked rarely to keep traffic low)
HEALTHCHECK --interval=15m --timeout=30s --start-period=60s --start-interval=10s \
  CMD curl -sf --max-time 25 --socks5-hostname 127.0.0.1:9050 https://check.torproject.org/api/ip | grep -q '"IsTor":true'
CMD ["tor", "-f", "/etc/tor/torrc"]
