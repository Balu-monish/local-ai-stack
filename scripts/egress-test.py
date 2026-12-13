"""Run inside a container (check-privacy.ps1 does this): can it reach the internet directly?

Expected on the locked-down network: direct connections blocked, Ollama reachable via the gateway,
and (for containers with a proxy configured) web traffic leaving through Tor.
"""
import json
import os
import socket
import urllib.request

leak = False


def direct(host, port):
    global leak
    try:
        socket.create_connection((host, port), timeout=6).close()
        leak = True
        return "OPEN  <-- LEAK"
    except Exception as e:
        return f"blocked ({type(e).__name__})"


print("  direct 1.1.1.1:443     ", direct("1.1.1.1", 443))
print("  direct example.com:443 ", direct("example.com", 443))

if os.environ.get("HTTPS_PROXY"):
    try:
        r = json.load(urllib.request.urlopen("https://check.torproject.org/api/ip", timeout=60))
        ok = r.get("IsTor") is True
        leak = leak or not ok
        print("  web via proxy          ", "through Tor" if ok else "NOT through Tor  <-- LEAK")
    except Exception as e:
        print("  web via proxy           failed:", type(e).__name__)

print("RESULT:", "LEAK" if leak else "ok")
