"""Search with SearXNG, fetch pages, and turn HTML or PDFs into plain text."""

from urllib.parse import urlsplit, urlunsplit

import httpx
import trafilatura

from .config import Config

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) research-agent/0.1"


def normalise_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower().removeprefix("www."), path, parts.query, ""))


class Web:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.client = httpx.Client(timeout=cfg.fetch_timeout, follow_redirects=True,
                                   headers={"User-Agent": USER_AGENT})

    def search(self, query: str) -> list[dict]:
        r = self.client.get(f"{self.cfg.searxng_url}/search", params={"q": query, "format": "json"})
        r.raise_for_status()
        out = []
        for item in r.json().get("results", [])[: self.cfg.results_per_query]:
            out.append({"url": item["url"], "title": item.get("title", ""),
                        "snippet": item.get("content", ""), "query": query})
        return out

    def fetch_text(self, url: str) -> tuple[str, str]:
        """Return (title, text). Raises on network errors; returns empty text if nothing readable."""
        r = self.client.get(url)
        r.raise_for_status()
        ctype = r.headers.get("content-type", "").lower()

        if "pdf" in ctype or url.lower().split("?")[0].endswith(".pdf"):
            return "", self._pdf_to_text(r.content, url)

        html = r.text
        text = trafilatura.extract(html, url=url, include_tables=True, include_comments=False,
                                   output_format="markdown", favor_recall=True) or ""
        meta = trafilatura.extract_metadata(html, default_url=url)
        title = (meta.title if meta and meta.title else "") or ""
        return title, text

    def _pdf_to_text(self, data: bytes, url: str) -> str:
        name = urlsplit(url).path.rsplit("/", 1)[-1] or "document.pdf"
        if not name.lower().endswith(".pdf"):
            name += ".pdf"
        r = httpx.post(f"{self.cfg.docling_url}/v1/convert/file",
                       files={"files": (name, data, "application/pdf")},
                       data={"to_formats": "md"}, timeout=300)
        r.raise_for_status()
        doc = r.json().get("document") or {}
        return doc.get("md_content") or ""
