"""Source quality: classify each source by where it comes from, from its URLs alone (no model call).

peer-reviewed > preprint > institutional > news / other web > vendor / market research.
A heuristic: it reads the domain and DOI, not the page, so treat the label as a hint for weighting.
"""

import re
from urllib.parse import urlsplit

# kind -> (score, label)
KINDS = {
    "own": (5, "your document"),
    "peer_reviewed": (5, "peer-reviewed"),
    "preprint": (4, "preprint"),
    "institutional": (3, "institutional"),
    "news": (2, "news"),
    "web": (2, "web"),
    "vendor": (1, "vendor/market"),
}

VENDOR_HOSTS = (
    "marketsandmarkets.com", "grandviewresearch.com", "fortunebusinessinsights.com", "precedenceresearch.com",
    "mordorintelligence.com", "alliedmarketresearch.com", "researchandmarkets.com", "imarcgroup.com",
    "globenewswire.com", "prnewswire.com", "businesswire.com", "einpresswire.com", "openpr.com",
    "verifiedmarketresearch.com", "marketresearchfuture.com", "gminsights.com", "factmr.com",
    "futuremarketinsights.com", "transparencymarketresearch.com", "databridgemarketresearch.com",
    "technavio.com", "idtechex.com", "statista.com",
)
VENDOR_WORDS = re.compile(r"market(research|insight|report|analysis|s?and)|press-?release", re.I)

PREPRINT_HOSTS = (
    "arxiv.org", "biorxiv.org", "medrxiv.org", "chemrxiv.org", "ssrn.com", "researchsquare.com",
    "preprints.org", "techrxiv.org", "osf.io", "openreview.net", "engrxiv.org", "psyarxiv.com",
)
# DOI prefixes registered to preprint servers (arXiv, bioRxiv/medRxiv, SSRN, Research Square,
# Preprints.org, ChemRxiv, TechRxiv)
PREPRINT_DOI = ("10.48550", "10.1101", "10.2139", "10.21203", "10.20944", "10.26434", "10.36227")

NEWS_HOSTS = (
    "spectrum.ieee.org", "reuters.com", "bbc.com", "bbc.co.uk", "nytimes.com", "theguardian.com", "wired.com",
    "techcrunch.com", "theverge.com", "arstechnica.com", "sciencedaily.com", "phys.org", "techxplore.com",
    "newatlas.com", "forbes.com", "cnbc.com", "bloomberg.com", "wsj.com", "ft.com", "axios.com",
    "venturebeat.com", "zdnet.com", "engadget.com", "newscientist.com", "scientificamerican.com",
    "quantamagazine.org", "technologyreview.com", "eurekalert.org", "interestingengineering.com",
    "cnn.com", "apnews.com", "washingtonpost.com", "economist.com", "therobotreport.com",
)

PEER_HOSTS = (
    "mdpi.com", "nature.com", "science.org", "sciencedirect.com", "springer.com", "link.springer.com",
    "wiley.com", "ieeexplore.ieee.org", "dl.acm.org", "frontiersin.org", "plos.org", "pnas.org",
    "iop.org", "iopscience.iop.org", "tandfonline.com", "sagepub.com", "cell.com", "academic.oup.com",
    "cambridge.org", "pubs.rsc.org", "pubs.acs.org", "bmj.com", "thelancet.com", "elifesciences.org",
    "ncbi.nlm.nih.gov", "europepmc.org", "jmlr.org", "proceedings.mlr.press", "aaai.org",
    "papers.nips.cc", "proceedings.neurips.cc", "openaccess.thecvf.com", "aclanthology.org",
    "hindawi.com", "biomedcentral.com", "jstor.org", "annualreviews.org", "emerald.com",
    "degruyter.com", "karger.com", "thieme-connect.com", "jamanetwork.com", "nejm.org",
    "aip.org", "pubs.aip.org", "spiedigitallibrary.org", "optica.org", "royalsocietypublishing.org",
    "scitation.org", "worldscientific.com", "ingentaconnect.com", "sciopen.com", "oaepublish.com",
    "neurips.cc", "icml.cc", "iclr.cc", "roboticsproceedings.org", "ijcai.org",
)
# Journals hosted on a university or society domain: Open Journal Systems paths, journal subdomains
JOURNAL_PATH = re.compile(r"/index\.php/[^/]+/article/|/ojs/", re.I)
JOURNAL_HOST = re.compile(r"^(e-?journals?|journals?|jurnal|ojs|revistas?|revues?)\.", re.I)
# University repositories (theses, accepted manuscripts): institutional
REPOSITORY_HOST = re.compile(r"^(iris|eprints|dspace|repository|researchrepository|repositorio|"
                             r"scholarship|escholarship|digitalcommons|research-repository)\.", re.I)
DOI_HOSTS = ("doi.org", "dx.doi.org", "oadoi.org")

INSTITUTIONAL = re.compile(r"(\.edu|\.gov|\.mil|\.int|\.ac\.[a-z]{2}|\.edu\.[a-z]{2}|\.gov\.[a-z]{2}"
                           r"|europa\.eu|\.gc\.ca|\.go\.jp|nasa\.gov|nist\.gov)$")


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower().split(":")[0].removeprefix("www.")


def _on(host: str, domains) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _doi(url: str) -> str:
    m = re.search(r"\b(10\.\d{4,9})/", url)
    return m.group(1) if m else ""


def classify(url: str, final_url: str = "") -> str:
    """Return one of KINDS for a source, from the URL searched and the URL it ended up at."""
    if url.startswith("knowledge://"):
        return "own"
    urls = [u for u in (url, final_url) if u]
    hosts = [_host(u) for u in urls]
    doi = next((d for d in map(_doi, urls) if d), "")

    institutional = any(INSTITUTIONAL.search(h) for h in hosts)
    # "press-release" in the path means vendor PR, except on a university or government site
    if any(_on(h, VENDOR_HOSTS) or VENDOR_WORDS.search(h) for h in hosts) or \
            (not institutional and any(VENDOR_WORDS.search(urlsplit(u).path) for u in urls)):
        return "vendor"
    if any(_on(h, PREPRINT_HOSTS) for h in hosts) or doi.startswith(PREPRINT_DOI):
        return "preprint"
    if any(_on(h, NEWS_HOSTS) for h in hosts):
        return "news"
    if any(_on(h, PEER_HOSTS) for h in hosts):
        return "peer_reviewed"
    if doi and any(_on(h, DOI_HOSTS) for h in hosts):
        return "peer_reviewed"  # a DOI that isn't a preprint's: almost always a journal or proceedings
    if any(JOURNAL_PATH.search(urlsplit(u).path) for u in urls) or any(JOURNAL_HOST.search(h) for h in hosts):
        return "peer_reviewed"
    if institutional or any(REPOSITORY_HOST.search(h) for h in hosts):
        return "institutional"
    return "web"


def score(kind: str) -> int:
    return KINDS.get(kind, KINDS["web"])[0]


def label(kind: str) -> str:
    return KINDS.get(kind, KINDS["web"])[1]
