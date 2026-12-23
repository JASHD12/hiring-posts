"""Links in a post: Google Forms, company ads, the date of a LinkedIn post. Opens only forms, their short links and the public
lists of Greenhouse, Ashby and Lever. Never linkedin.com or lnkd.in, and never an address that a post makes up."""
import collections, datetime, gzip, json, re, threading, time, urllib.error, urllib.request
from urllib.parse import parse_qs, urlsplit
from radar import core, sources
from radar.mail import line

URL = re.compile(r"(?i)\bhttps?://[^\s<>\"'`|\\^{}\[\]]+|(?<![\w./@-])(?:forms\.gle|docs\.google\.com/forms|(?:www\.)?linkedin\.com|lnkd\.in|wa\.me|t\.me)/[^\s<>\"'`|\\^{}\[\]]+")
FORM = re.compile(r"^(?:/a/[^/]+)?/forms(?:/u/\d+)?/d/(e/)?([\w-]{20,})")
_lock, _next, _boards = threading.Lock(), collections.defaultdict(float), {}


class Elsewhere(Exception):
    """The address leads to a host this program does not open."""


def host(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def find(text):
    """All links of a text, in order, each one once."""
    out = []
    for u in URL.findall(text):
        u = u.rstrip(".,;:!?*_~…")
        while u.endswith(")") and u.count(")") > u.count("("):
            u = u[:-1].rstrip(".,;:!?*_~…")
        out.append(u if re.match(r"(?i)https?://", u) else "https://" + u)
    return list(dict.fromkeys(u for u in out if host(u)))


def plain(page):
    """HTML of a source -> text that still holds the links."""
    def one(m):
        url, name = core.html.unescape(m[1]), core.html.unescape(re.sub(r"<[^>]+>", "", m[2])).strip()
        return f" {url} " if not name or re.match(r"(?i)https?:|www\.", name) or name.rstrip("…. ") in url else f"{name} ( {url} )"
    page = re.sub(r"(?is)<a\b[^>]*?\bhref=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", one, page or "")
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[^\S\n]+", " ", core.clean(page))).strip()


# ---- the web ----
class Stay(urllib.request.HTTPRedirectHandler):
    def __init__(self, hosts):
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if host(newurl) not in self.hosts or urlsplit(newurl).scheme != "https":
            raise Elsewhere(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def get(url, hosts):
    """-> (last address, text). Raises Elsewhere when the address leads away from these hosts."""
    if host(url) not in hosts:
        raise Elsewhere(url)
    with _lock:
        wait = max(0.0, _next[host(url)] - time.time())
        _next[host(url)] = max(_next[host(url)], time.time()) + 1.0
    time.sleep(wait)
    ask = urllib.request.Request(url, headers={"User-Agent": "job-board-check/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.build_opener(Stay(hosts)).open(ask, timeout=20) as r:
        raw = r.read(5_000_000)
        return r.url, (gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw).decode("utf-8", "replace")


# ---- Google Forms ----
def form_id(url):
    """One name for all addresses of the same form, or None."""
    m = FORM.match(urlsplit(url).path) if host(url) == "docs.google.com" else None
    return f"https://docs.google.com/forms/d/{m[1] or ''}{m[2]}/viewform" if m else None


def is_form(url):
    return host(url) == "forms.gle" or bool(form_id(url))


def parse_form(page):
    """Title, description and questions out of the page of a form. The questions are only read, never answered."""
    m = re.search(r"FB_PUBLIC_LOAD_DATA_ = (.*?);</script>", page, re.S)
    d = json.loads(m[1]) if m else None
    if not d:
        return None
    f, at = d[1], lambda x, *path: at(x[path[0]], *path[1:]) if path and isinstance(x, list) and len(x) > path[0] else None if path else x
    ask = []
    for q in at(f, 1) or []:
        name, options = line(at(q, 1) or "", 300), [line(o[0], 80) for o in at(q, 4, 0, 1) or [] if isinstance(o, list) and o and isinstance(o[0], str) and o[0]]
        if name:
            ask.append(name + (f" [{' | '.join(options[:12])}]" if options else "") + (" *" if at(q, 4, 0, 2) else ""))
    org = re.search(r"This form was created inside of ([^<]{2,90})", page)
    return {"title": line(at(f, 8) or at(d, 3) or "", 200), "text": core.clean(str(at(f, 0) or ""))[:12000], "ask": ask[:80],
            "org": line(core.html.unescape(org[1]), 90).rstrip(". ") if org else ""}


def form(url):
    """-> {"state": open | closed | login | gone | unread, "url", "title", "text", "ask", "org"}"""
    out = {"state": "unread", "url": form_id(url) or url, "title": "", "text": "", "ask": [], "org": ""}
    try:
        if not sources.sites.allowed(form_id(url) or url):
            return out
        last, page = get(form_id(url) or url, {"forms.gle", "docs.google.com"})
    except Elsewhere as e:
        return {**out, "state": "login" if host(str(e)) == "accounts.google.com" else "unread"}
    except urllib.error.HTTPError as e:
        return {**out, "state": {401: "login", 403: "login", 404: "gone", 410: "gone"}.get(e.code, "unread")}
    except (OSError, ValueError, sources.Paused):                # network, a damaged answer
        return out
    out["url"] = form_id(last) or out["url"]
    if urlsplit(last).path.endswith("/closedform"):
        return {**out, "state": "closed"}
    try:
        got = parse_form(page)
    except (ValueError, TypeError, IndexError, KeyError, AttributeError):
        got = None
    return {**out, **got, "state": "open"} if got else out


# ---- company ads ----
def ad_ref(url):
    """-> (system, company, id or "") for a link to Greenhouse, Ashby or Lever, else None"""
    u, h = urlsplit(url), host(url)
    path, q = [x for x in u.path.split("/") if x], parse_qs(u.query)
    if path[:1] == ["embed"] and q.get("for"):
        path = [q["for"][0], "jobs", (q.get("token") or [""])[0]]
    if not path or not re.fullmatch(r"\w[\w.%-]*", path[0]):       # the name goes into an address
        return None
    if h in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        return "gh", path[0], path[2] if path[1:2] == ["jobs"] and len(path) > 2 and path[2].isdigit() else ""
    if h in ("jobs.ashbyhq.com", "jobs.lever.co"):
        return "as" if "ashby" in h else "lv", path[0], path[1] if len(path) > 1 and re.fullmatch(r"[0-9a-f-]{36}", path[1]) else ""
    return None


def is_ad(url):
    return host(url) == "grnh.se" or bool(ad_ref(url))


def jobs_of(system, company):
    """The public list of one company, read once per run. None: it cannot be read."""
    if (system, company) not in _boards:
        try:
            data, _ = sources.call(system, sources.addresses(system, company)[0])
            _boards[system, company] = list({"gh": sources.greenhouse, "as": sources.ashby, "lv": sources.lever}[system](company, data))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, sources.Paused):
            _boards[system, company] = None
    return _boards[system, company]


def name(title):
    return core.same_job("", "", title)[2]


def alike(a, b):
    """The same role in other words: "ML Engineer" and "Senior ML Engineer (Backend)"."""
    a, b = (set(core.words(re.sub(r"(?i)\b(?:senior|sr|junior|jr|staff|lead|the|and|of)\b", " ", x))) for x in (a, b))
    return bool(a and b) and len(a & b) >= 0.6 * min(len(a), len(b)) and len(a & b) >= min(2, len(a), len(b))


def ad(url, title=""):
    """The company's own ad behind a link -> {"state": open | gone | unread, "url", "board", "title", "where", "date", "kind", "text"}.
    A link to the whole list counts only when exactly one job there has this title or one like it."""
    out = {"state": "unread", "url": url, "board": "", "title": "", "where": "", "date": "", "kind": "", "text": ""}
    try:
        if host(url) == "grnh.se":                               # the short links of Greenhouse
            try:
                url = get(url, {"grnh.se"})[0]
            except Elsewhere as e:
                url = str(e)
        ref = ad_ref(url)
        if not ref:
            return out
        system, company, i = ref
        out.update(board=company)
        jobs = jobs_of(system, company)
        if jobs is None:
            return out
        hits = [j for j in jobs if (j.id == i if i else title and name(j.title) == name(title))] or [j for j in jobs if title and not i and alike(j.title, title)]
        if len(hits) != 1:
            return {**out, "state": "gone" if i else "unread"}
        j = hits[0]
        return {**out, "state": "open", "url": j.url if host(j.url) and j.url.startswith("https://") else url, "title": line(j.title, 160), "where": line("; ".join(dict.fromkeys(x.strip() for x in j.where.split(";") if x.strip())), 200),
                "date": j.date, "kind": j.kind, "text": sources.full_text(j)[:30000]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, sources.Paused):
        return out


# ---- LinkedIn: only the address itself is read ----
def is_linkedin(url):
    return bool(re.search(r"(?:^|\.)(?:linkedin\.com|lnkd\.in)$", host(url)))


def posted(url):
    """The day of a LinkedIn post: its number holds the time in milliseconds."""
    m = re.search(r"(?:activity|share|ugcPost)[-:](\d{19})(?!\d)", url.replace("%3A", ":")) if is_linkedin(url) else None
    return str(datetime.datetime.fromtimestamp((int(m[1]) >> 22) / 1000, datetime.timezone.utc).date()) if m else ""
