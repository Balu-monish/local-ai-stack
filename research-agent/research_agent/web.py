"""Search with SearXNG, fetch pages, and turn HTML or PDFs into plain text."""

import re
from urllib.parse import quote, urlsplit, urlunsplit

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


_ARXIV_ABS = re.compile(r"^https?://(?:www\.|export\.)?arxiv\.org/abs/([^?#]+?)/?$", re.I)
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s?#&]+)")
# A page shorter than this is likely an abstract or a stub: try the full text or an open-access copy
FULL_TEXT_CHARS = 3000


def arxiv_full_text(url: str) -> list[str]:
    """arXiv abstract pages hold only the abstract: the HTML full text, then the PDF, instead."""
    m = _ARXIV_ABS.match(url)
    if not m:
        return []
    paper = m.group(1)
    return [f"https://arxiv.org/html/{paper}", f"https://arxiv.org/pdf/{paper}"]


def find_doi(*urls: str) -> str:
    for u in urls:
        m = _DOI.search(u or "")
        if m:
            return m.group(1).rstrip(".,;)")
    return ""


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
        """Return (title, text, URL the text came from). For arXiv abstracts, read the full text;
        when a page is blocked or only a stub and has a DOI, look for an open-access copy (OpenAlex).
        Raises the first error if nothing could be read; returns empty text if nothing readable."""
        tried, first_error, best = [], None, ("", "", url)
        for candidate in arxiv_full_text(url) + [url]:
            got = self._try(candidate, tried)
            if isinstance(got, Exception):
                first_error = first_error or got
                continue
            if len(got[1]) > len(best[1]):
                best = got
            if len(got[1]) >= FULL_TEXT_CHARS:
                return got
        doi = find_doi(url, best[2])
        if doi:
            for candidate in self.open_access_urls(doi):
                got = self._try(candidate, tried)
                if not isinstance(got, Exception) and len(got[1]) > len(best[1]):
                    best = (got[0] or best[0], got[1], got[2])
                    if len(got[1]) >= FULL_TEXT_CHARS:
                        break
        if not best[1] and first_error:
            raise first_error
        return best

    def _try(self, url: str, tried: list[str]):
        key = normalise_url(url)
        if key in tried:
            return RuntimeError("already tried")
        tried.append(key)
        try:
            return self._fetch_one(url)
        except Exception as e:
            return e

    def open_access_urls(self, doi: str) -> list[str]:
        """Open-access copies of a paper (repository, preprint, publisher OA) from OpenAlex. Only the
        DOI is sent, through the same connection as page fetches (Tor in Tor mode)."""
        try:
            r = self.client.get(f"https://api.openalex.org/works/doi:{quote(doi, safe='/')}",
                                headers={"Accept": "application/json"})
            r.raise_for_status()
            work = r.json()
        except Exception:
            return []
        urls = []
        locations = [work.get("best_oa_location") or {}] + (work.get("locations") or [])
        for loc in locations:
            if not loc or not loc.get("is_oa"):
                continue
            for key in ("pdf_url", "landing_page_url"):
                u = loc.get(key)
                if u and u not in urls and not u.startswith("https://doi.org/"):
                    urls.append(u)
        return urls[:4]

    def _fetch_one(self, url: str) -> tuple[str, str, str]:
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
