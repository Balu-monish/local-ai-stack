"""Your own documents: search Open WebUI knowledge collections and read their files.

Everything here talks to Open WebUI on 127.0.0.1 only (never through Tor or any proxy). The API key
comes from OPEN_WEBUI_API_KEY in the repo's .env; in Open WebUI it can be limited to the knowledge,
retrieval and file endpoints (Admin Panel > Settings > General > API Key Endpoint Restrictions).
"""

import re

import httpx

from .config import Config

KNOWLEDGE_SCHEME = "knowledge://"


class DocsUnavailable(RuntimeError):
    pass


def doc_url(collection_id: str, file_id: str) -> str:
    return f"{KNOWLEDGE_SCHEME}{collection_id}/{file_id}"


def is_doc_url(url: str) -> bool:
    return url.startswith(KNOWLEDGE_SCHEME)


class Docs:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        if not cfg.openwebui_api_key:
            raise DocsUnavailable(
                "no Open WebUI API key: create one in Open WebUI (Settings > Account > API Keys) and add "
                "OPEN_WEBUI_API_KEY=sk-... to the .env file in the repo folder")
        self.client = httpx.Client(base_url=cfg.openwebui_url, timeout=120, trust_env=False,
                                   headers={"Authorization": f"Bearer {cfg.openwebui_api_key}"})
        self.collections: dict[str, str] = {}   # id -> name

    def _get(self, path: str, **params):
        r = self.client.get(path, params=params)
        if r.status_code in (401, 403):
            raise DocsUnavailable(f"Open WebUI refused the API key for {path} (HTTP {r.status_code}). Check that "
                                  "API keys are enabled and, if endpoint restrictions are on, that /api/v1/knowledge, "
                                  "/api/v1/retrieval/query/collection and /api/v1/files are allowed")
        r.raise_for_status()
        return r.json()

    def use(self, names: list[str]) -> dict[str, str]:
        """Find the knowledge collections with these names (case-insensitive). Raises if one is missing."""
        found, page = {}, 1
        while True:
            data = self._get("/api/v1/knowledge/", page=page)
            items = data.get("items", data) if isinstance(data, dict) else data
            for k in items or []:
                found.setdefault(k.get("name", "").strip().lower(), (k["id"], k.get("name", "")))
            total = data.get("total", 0) if isinstance(data, dict) else 0
            if not items or len(found) >= total:
                break
            page += 1
        missing = [n for n in names if n.strip().lower() not in found]
        if missing:
            have = ", ".join(sorted(v[1] for v in found.values())) or "none"
            raise DocsUnavailable(f"no knowledge collection named {', '.join(missing)} (you have: {have})")
        self.collections = {found[n.strip().lower()][0]: found[n.strip().lower()][1] for n in names}
        return self.collections

    def search(self, query: str) -> list[dict]:
        """Best-matching passages across the chosen collections, grouped by file, best file first.
        Each result: {url, file_id, title, collection, score, snippet, query}."""
        by_file: dict[str, dict] = {}
        for cid, cname in self.collections.items():
            r = self.client.post("/api/v1/retrieval/query/collection",
                                 json={"collection_names": [cid], "query": query, "k": self.cfg.doc_passages_per_query})
            if r.status_code in (401, 403):
                raise DocsUnavailable(f"Open WebUI refused the document search (HTTP {r.status_code})")
            r.raise_for_status()
            data = r.json()
            docs = (data.get("documents") or [[]])[0]
            metas = (data.get("metadatas") or [[]])[0]
            scores = (data.get("distances") or [[]])[0]
            for i, (text, meta) in enumerate(zip(docs, metas)):
                meta = meta or {}
                fid = meta.get("file_id") or meta.get("source") or ""
                if not fid:
                    continue
                score = float(scores[i]) if i < len(scores) and scores[i] is not None else 0.0
                item = by_file.get(fid)
                if item is None or score > item["score"]:
                    by_file[fid] = {"url": doc_url(cid, fid), "file_id": fid, "collection": cname,
                                    "title": meta.get("name") or meta.get("source") or fid,
                                    "score": score, "snippet": (text or "")[:300], "query": query}
        return sorted(by_file.values(), key=lambda d: -d["score"])

    def read(self, url: str) -> tuple[str, str, str]:
        """(title, text, url) of a file, as Open WebUI parsed it (Docling for PDFs)."""
        fid = url[len(KNOWLEDGE_SCHEME):].split("/", 1)[-1]
        data = self._get(f"/api/v1/files/{fid}/data/content")
        return "", data.get("content") or "", url


# ------------------------------------------------------------------ privacy guard

_WORD = re.compile(r"[a-z][a-z0-9'-]{2,}|\d[\d.,]*\d")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


class QueryGuard:
    """Keeps private document text out of web queries.

    A web query is withheld if it contains a word or number that appears in your documents but not in
    the question, the web pages read or the web search results. Those words can only have come from
    your documents. Withheld queries are still used to search your documents, which stays local."""

    def __init__(self, question: str):
        self.public = _words(question)
        self.private: set[str] = set()

    def add_public(self, text: str):
        self.public |= _words(text)

    def add_private(self, text: str):
        self.private |= _words(text)

    def leaks(self, query: str) -> list[str]:
        return sorted(w for w in _words(query) if w in self.private and w not in self.public)
