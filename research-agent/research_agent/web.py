"""Search with SearXNG, fetch pages, and turn HTML or PDFs into plain text."""

from urllib.parse import urlsplit, urlunsplit

import httpx
import trafilatura

from .config import Config

# The same headers Tor Browser sends, so fetches don't stand out (no tool name, no OS details)
FETCH_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


class TorUnavailable(RuntimeError):
    pass


def normalise_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower().removeprefix("www."), path, parts.query, ""))


class Web:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        # Local services (SearXNG, Docling): never through a proxy
        self.local = httpx.Client(timeout=cfg.fetch_timeout, trust_env=False)
        # Web pages: through Tor in Tor mode (stack-mode.ps1)
        self.client = httpx.Client(
            timeout=cfg.fetch_timeout * (2 if cfg.use_tor else 1),   # Tor is slower
            follow_redirects=True,
            headers=FETCH_HEADERS,
            proxy=cfg.tor_proxy if cfg.use_tor else None,
            trust_env=False,
        )

    def check_tor(self) -> str:
        """Kill switch: confirm fetches really leave through Tor. Returns the exit IP; raises otherwise."""
        try:
            r = self.client.get("https://check.torproject.org/api/ip", timeout=60)
            data = r.json()
        except Exception as e:
            raise TorUnavailable(f"can't reach the internet through Tor at {self.cfg.tor_proxy}: {e}") from e
        if not data.get("IsTor"):
            raise TorUnavailable("traffic is NOT going through Tor")
        return data.get("IP", "?")

    def search(self, query: str) -> list[dict]:
        r = self.local.get(f"{self.cfg.searxng_url}/search",
                           params={"q": query, "format": "json", "categories": self.cfg.search_categories})
        r.raise_for_status()
        out = []
        for item in r.json().get("results", [])[: self.cfg.results_per_query]:
            out.append({"url": item["url"], "title": item.get("title", ""),
                        "snippet": item.get("content", ""), "query": query})
        return out

    def fetch_text(self, url: str) -> tuple[str, str, str]:
        """Return (title, text, final URL after redirects). Raises on network errors; returns empty
        text if nothing readable."""
        r = self.client.get(url)
        r.raise_for_status()
        final = str(r.url)
        ctype = r.headers.get("content-type", "").lower()

        if "pdf" in ctype or url.lower().split("?")[0].endswith(".pdf"):
            return "", self._pdf_to_text(r.content, url), final

        html = r.text
        text = trafilatura.extract(html, url=url, include_tables=True, include_comments=False,
                                   output_format="markdown", favor_recall=True) or ""
        meta = trafilatura.extract_metadata(html, default_url=url)
        title = (meta.title if meta and meta.title else "") or ""
        return title, text, final

    def _pdf_to_text(self, data: bytes, url: str) -> str:
        name = urlsplit(url).path.rsplit("/", 1)[-1] or "document.pdf"
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        r = self.local.post(f"{self.cfg.docling_url}/v1/convert/file",
                            files={"files": (name, data, "application/pdf")},
                            data={"to_formats": "md"}, timeout=300)
        r.raise_for_status()
        doc = r.json().get("document") or {}
        return doc.get("md_content") or ""
