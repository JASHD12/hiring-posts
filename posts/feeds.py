"""The three sources that allow programs: Hacker News "Who is hiring", hasjob.co and python.org."""
import re, time, xml.etree.ElementTree as xml
from radar import core, sources
from radar.mail import line
from . import links

HN, ATOM = "https://hn.algolia.com/api/v1/search_by_date", "{http://www.w3.org/2005/Atom}"
NAMES = {"hn": "Hacker News", "hj": "hasjob.co", "py": "python.org", "add": "Added by you"}


def post(s, i, url, text, date="", title="", company="", where=""):
    """One post as it is stored. Title, company and place are known only when the source has fields for them."""
    return {"s": s, "id": str(i), "u": url, "d": date, "text": text[:40000], "t": line(title, 160), "c": line(company, 80), "w": line(where, 160)}


def hacker_news(since):
    """New top-level posts of the newest thread. since: seconds since 1970, 0 = all of them."""
    threads, _ = sources.call("", f"{HN}?query=hiring&tags=story,author_whoishiring&hitsPerPage=10")
    thread = next(h["objectID"] for h in threads["hits"] if re.match(r"Ask HN: Who is hiring", h.get("title") or ""))
    data, _ = sources.call("", f"{HN}?tags=comment,story_{thread}&numericFilters=created_at_i%3E{int(since)}&hitsPerPage=1000")
    return [post("hn", h["objectID"], f"https://news.ycombinator.com/item?id={h['objectID']}", links.plain(h["comment_text"]), h["created_at"][:10])
            for h in data["hits"] if str(h.get("parent_id")) == thread and h.get("comment_text")]


def hasjob(_=0):
    raw, _ = sources.call("", "https://hasjob.co/feed", raw=True)
    out = []
    for x in xml.fromstring(raw).iter(ATOM + "entry"):
        url, page = x.find(ATOM + "link").get("href"), x.findtext(ATOM + "content") or ""
        firm = re.search(r"(?s)<strong>\s*<a\b[^>]*>(.*?)</a>", page)
        out.append(post("hj", url.rstrip("/").rpartition("/")[2], url, links.plain(page), (x.findtext(ATOM + "published") or x.findtext(ATOM + "updated") or "")[:10],
                        x.findtext(ATOM + "title") or "", core.clean(firm[1]) if firm else "", x.findtext(ATOM + "location") or ""))
    return out


def python_org(_=0):
    raw, _ = sources.call("", "https://www.python.org/jobs/feed/rss/", raw=True)
    out = []
    for x in xml.fromstring(raw).iter("item"):
        url, page = x.findtext("link") or "", x.findtext("description") or ""
        title, _, firm = (x.findtext("title") or "").rpartition(", ")
        if re.fullmatch(r"(?i)(?:inc|llc|ltd|gmbh|corp|co)\.?", firm):          # "Engineer, Acme, Inc."
            title, _, more = title.rpartition(", ")
            firm = f"{more}, {firm}"
        where, _, text = page.partition("\n")
        out.append(post("py", re.sub(r"\D", "", url), url, links.plain(text), "", title or firm, firm if title else "", where))
    return out


READ = {"hn": hacker_news, "hj": hasjob, "py": python_org}
HOME = {"hn": HN, "hj": "https://hasjob.co/feed", "py": "https://www.python.org/jobs/feed/rss/"}


def read(name, since=0):
    if not sources.sites.allowed(HOME[name]):
        raise sources.Refused
    return READ[name](since)


def newest(rows):
    """Seconds since 1970 of the last day read, one day earlier: the search of Hacker News can show a post late."""
    last = max((r["d"] for r in rows if r["d"]), default="")
    return time.mktime(time.strptime(last, "%Y-%m-%d")) - 86400 if last else 0
