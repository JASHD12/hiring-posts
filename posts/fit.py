"""One job of a post, compared with the profile. The rules are those of Job Radar (radar/core.py), plus what only posts have."""
import datetime, re, signal
from radar import core
from radar.mail import line
from . import extract, lands, links, trust
from .links import alike, name

FILL = "\n" + ". " * 80                                          # core.judge() gives up below 80 words
OUT = {"student": "an internship or student job", "internship": "an internship", "part-time": "part-time work", "contract": "contract work", "title": "the title is not the kind of job you apply to",
       "other technology": "the title names a technology your kit does not have", "spoken language": "the title asks for another language", "closed": "closed: no more applications", "old": "older than 30 days", "template": "an unfinished template"}
TEMPLATE = re.compile(r"(?i)\[\s*(?:company|location|role|job title|eligible|salary|remote)\b[^\]\n]{0,40}\]")
OFFICE = re.compile(r"(?i)\b(?:hybrid|on-?site|in[\s-]person|in[\s-]office)\b")
FAR = "remote, but only for people who live in "


class TooSlow(Exception):
    pass


def _bell(*_):
    raise TooSlow


def judge(p, title, text, where, company, seconds=5):
    """core.judge() with a time limit: a single strange post must never stop every run. Main thread only."""
    before = signal.signal(signal.SIGALRM, _bell)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return core.judge(p, title, text + (FILL if len(text.split()) < 80 else ""), where, company)
    except Exception:                                            # also TooSlow
        return "unsure", 0, ["odd text"], set(), set()
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def plain(company):
    return re.sub(r"\W+|\b(?:gmbh|ag|se|inc|ltd|limited|pvt|private|llc)\b", "", company.lower())


def without(title, company):
    """ "Data Engineer at Acme" -> "Data Engineer", also "Data Engineer at Acme, Pune" of "Acme Solutions" """
    c, first = re.escape(company), re.escape((company.split() or [""])[0])
    title = re.sub(rf"\s+(?:at|@)\s+{first}\b.{{0,40}}$", "", title) if len(first) > 3 else title
    return (re.sub(rf"(?i)^{c}\s*[|:–—-]\s*|\s*(?:,|\bat\b|@|[|:–—-])\s*{c}\W*$", "", title) if c else title).strip() or title


def poster(title, company, text):
    """hasjob names the person who posts, some titles name the company: "AI Engineer | Acme" of "Ravi" at acme.com -> AI Engineer, Acme"""
    bits = [b.strip() for b in title.split("|") if b.strip()]
    roles, others = [b for b in bits if extract.ROLE.search(b)], [b for b in bits if not extract.ROLE.search(b)]
    if len(bits) < 2 or len(roles) != 1:
        return title, company
    hosts = " ".join(plain(u.split("/")[2]) for u in links.find(text) if u.count("/") > 1)
    firm = next((b for b in others if len(plain(b)) > 3 and plain(b) in hosts), "")
    return roles[0], firm if firm and plain(company) not in hosts else company


def technical(p, skills):
    """Posts tell much about the company: "marketing" or "payroll" there is its business, no skill it asks for. Only techniques count."""
    known = {t.lower() for t in p["tech"]}
    return {s for s in skills if s.lower() in known}


def studies(p):
    """The years in which the studies of the kit end. Empty when the kit does not say it."""
    base = ((p.get("part") or {}).get("experience_bank.yaml") or {}).get("base") or {}
    out = set()
    for e in core.rows(base.get("education")) if isinstance(base, dict) else []:
        years = [int(y) for y in re.findall(r"\b(20[0-4]\d)\b", str(e.get("date")))]
        out |= {years[-1]} if years else set()
    return out


def full_text(post, forms, ad):
    """What the owner reads and what is judged."""
    out = [post["text"]]
    for f in forms:
        out += ["\n\n--- Google Form: " + (f["title"] or "without a title") + "\n" + f["text"]] if f["text"] or f["title"] else []
        out += ["\nQuestions of the form\n" + "\n".join("- " + q for q in f["ask"])] if f["ask"] else []
    return "\n".join(out + ([f"\n\n--- Ad of the company: {ad['title']}\n{ad['text']}"] if ad else [])).strip()


def live(forms):
    return [f for f in forms if f["state"] not in ("closed", "gone")]


def jobs(post, refused=lambda title, company: None):
    """The jobs of one stored post -> [(job, forms, ad, state)]. A company's own ad knows better than the post. state: "" | closed"""
    forms, ads = list(post.get("forms", {}).values()), post.get("ads", {})
    text = "\n".join([post["text"]] + [f"{f['title']}\n{f['text']}\n" + "\n".join(f["ask"]) for f in forms])
    x = post.get("x")
    found = x["jobs"] if x else extract.rules(post, text)
    good, used, out = [a for a in ads.values() if a["state"] == "open"], set(), []
    shut, ended = extract.closed(post["text"]), bool(forms) and not live(forms)
    for j in found:
        firm = j["c"] or next((f["org"] for f in forms if f["org"] and plain(f["org"]) in plain(text)), "")
        title, firm = poster(j["t"], firm, post["text"])
        title = extract.focus(without(title, firm), lambda t: refused(t, firm), post["text"])
        j = {**j, "c": firm, "t": title}
        linked = [a for u, a in ads.items() if u in j["links"]]
        mine = [a for a in linked if a["state"] == "open"] or [a for a in good if name(a["title"]) == name(j["t"])] or [a for a in good if alike(a["title"], j["t"])] or (good if len(good) == len(found) == 1 else [])
        ad = next((a for a in mine if a["url"] not in used), None)
        gone = bool(linked or ads) and all(a["state"] == "gone" for a in linked or ads.values())
        if ad:
            used.add(ad["url"])
            know = extract.facts(ad["title"] + " " + ad["kind"], ad["text"])
            j = {**j, "t": ad["title"] or j["t"], "w": ad["where"] or j["w"], "cc": [] if ad["where"] else j["cc"], "c": j["c"] or line(ad["board"], 60),
                 "kind": know["kind"] if know["kind"] != "not stated" else j["kind"], "visa": j["visa"] if j["visa"] != "not stated" else know["visa"], "pay": j["pay"] or know["pay"]}
        out.append((j, forms, ad, "closed" if shut or not ad and (ended or gone) else ""))
    for a in good:                                               # an ad the post links to without naming the role
        if a["url"] not in used and len(out) < extract.MOST:
            know = extract.facts(a["title"] + " " + a["kind"], a["text"])
            firm = next((j["c"] for j in found if j["c"]), "") or line(a["board"], 60)
            out.append(({"t": a["title"], "c": firm, "w": a["where"], "cc": [], **know}, forms, a, "closed" if shut else ""))
    return out


def spots(job):
    """-> (set of places, note). The countries that Claude named help when a town is unknown."""
    codes = {"US": "USA", "DE": "Germany", "IN": "India", "GB": "United Kingdom", "UK": "United Kingdom", "AE": "United Arab Emirates", "SG": "Singapore", "CA": "Canada", "NL": "Netherlands", "CH": "Switzerland",
             "FR": "France", "AT": "Austria", "IE": "Ireland", "ES": "Spain", "PT": "Portugal", "IT": "Italy", "PL": "Poland", "SE": "Sweden", "DK": "Denmark", "NO": "Norway", "FI": "Finland", "BE": "Belgium"}
    where = " ; ".join([job["w"]] + [codes[c] for c in job["cc"] if c in codes])
    found, note = lands.lands(where)
    if any(c not in codes for c in job["cc"]) and not found - {"RE"}:
        found, note = (found - {"RE"} if note else found) | {"XX"}, "remote only inside that country" if note else ""
    return found, note


def card(p, key, post, n, job, forms, ad, state, today, days):
    """-> one record. `out` tells why it is no job for the list, `v` is the verdict, `why` the reasons."""
    text, (found, note) = full_text(post, forms, ad), spots(job)
    own = ad["text"] if ad and len(ad["text"].split()) >= 80 else text          # other jobs of the same post must not count
    title, abroad = job["t"], bool(found) and not found & {"DE", "IN", "RE"}
    v, points, why, has, miss = judge(p, title, own, lands.main(found), job["c"])
    why = [w for w in why if w != "too little text"]
    if not ad:                                                   # an ad says what a company wants, a post also what it does
        has, miss = technical(p, has), technical(p, miss)
        if v in ("good fit", "gap") and sum(p["proof"][s] == 1 for s in has) < 4:
            v, why = "unsure", ["names few of your techniques"] + why
    if job["years"] and job["years"] > p["years"] and not any("years" in w for w in why):
        why.append(f"{job['years']}+ years")
        v = "long shot" if job["years"] - p["years"] >= 2.5 else "gap" if v == "good fit" else v
    if core.LEVELS.index(p["german"]) < core.LEVELS.index("b2") and extract.GERMAN.search(own) and not any("German" in w for w in why):
        v, why = "long shot", ["German required"] + why
    ends = studies(p)
    if job["batch"] and ends and not ends & set(job["batch"]):
        v, why = "long shot", [f"only for graduates of {', '.join(map(str, job['batch']))}"] + why
    if abroad and note and job["visa"] != "offered" and not OFFICE.search(job["w"]):
        v, why, note = "long shot", [FAR + note.removeprefix("remote only inside ")] + why, ""
    if job["visa"] == "refused" and (abroad or note == lands.UNKNOWN and not found & {"DE", "IN"}):
        v, why = "long shot", ["no visa: only for people who may already work there"] + [w for w in why if w != "no visa sponsorship"]
    date = post["d"] or post["first"][:10]
    gone = core.title_out(p, title, job["c"]) or (job["kind"] if job["kind"] in OUT else None) or state or ("template" if TEMPLATE.search(post["text"][:300]) else None) or ("old" if (today - datetime.date.fromisoformat(date)).days > days else None)
    good = [note] if note else []
    good += ["visa not stated"] if abroad and job["visa"] == "not stated" else ["visa support offered"] if job["visa"] == "offered" and lands.main(found) != "IN" else []
    good += ["full-time is not stated"] if job["kind"] == "not stated" else []
    good += [{"login": "the form opens only after a Google login", "unread": "the form could not be read"}[f["state"]] for f in live(forms) if f["state"] != "open"][:1]
    url = ad["url"] if ad else next((f["url"] for f in live(forms)), "") or next((u for u in job["links"] if not links.is_linkedin(u)), "") or apply_link(post)
    result, reasons = trust.check(post["text"], forms, job["c"], ad["board"] if ad else "", post["s"] in ("hj", "py"))
    return {"s": post["s"], "b": post["s"], "id": " abcdefghijkl"[n].strip() + post["id"], "post": key, "t": title, "c": job["c"], "w": {"DE": "DE", "IN": "IN"}.get(lands.main(found), "EU"), "spots": sorted(found), "where": job["w"],
            "d": post["d"], "first": post["first"], "u": url, "from": post["u"], "v": "long shot" if gone else v, "score": points, "why": ([OUT.get(gone, gone)] if gone else []) + why, "out": gone, "good": good,
            "abroad": abroad and job["visa"] == "not stated", "has": sorted(has), "miss": sorted(miss), "own": rare(p, has), "kind": job["kind"], "visa": job["visa"], "pay": job["pay"], "until": job["until"], "quote": job["quote"],
            "forms": [f["url"] for f in forms], "ask": [q for f in forms for q in f["ask"]], "ad": ad["url"] if ad else "", "trust": [result, reasons], "text": text}


def rare(p, has):
    """The skills that say most, rarest first, as in Job Radar."""
    weight = lambda s: -core.math.log((p["n"] + 1) / (p["df"][s] + 0.5)) * p["proof"][s]
    return sorted(has, key=lambda s: (weight(s), s))[:8]


def apply_link(post):
    """The first link that looks like a way to apply, else the post itself."""
    urls = [u for u in links.find(post["text"]) if u.startswith("https://") and not links.is_linkedin(u) and not trust.fake_google(u)]
    way = re.compile(r"(?i)job|career|apply|hiring|position|form|tally\.so|notion|recruit|greenhouse|lever\.co|ashby|workable|join|roles?\b|typeform")
    return next((u for u in urls if way.search(u.partition("://")[2].partition("?")[0])), "") or post["u"] or next(iter(urls), "")


def points(match, rec):
    """0 to 100. Job Radar's number does not know the verdict "long shot" and nothing about visas."""
    n, near = match.points({**rec, "v": "unsure" if rec["v"] == "long shot" else rec["v"]})
    return max(0, n - (20 if rec["v"] == "long shot" else 0) - (10 if rec["abroad"] else 0)), near


def together(cards):
    """Several roles of one post with the same text and the same link are one card: the program cannot tell them apart. A post added by hand keeps a card for each role."""
    out, seen = [], {}
    for c in sorted(cards, key=lambda c: (c["v"] == "long shot", -c["match"], c["id"])):
        first = seen.setdefault((c["post"], c["u"]), c) if c["s"] != "add" and not c["ad"] and not c["out"] else c
        if first is c:
            c["also"] = []
            out.append(c)
        else:
            first["also"].append(c["t"])
    return out


def same(a, b):
    """Is this the same job in two posts?"""
    if a["post"] == b["post"]:
        return False
    if a["ad"] and a["ad"] == b["ad"]:
        return True
    if a["c"] and b["c"] and plain(a["c"]) != plain(b["c"]):      # two companies can use the same words
        return False
    title = name(a["t"]) == name(b["t"]) or alike(a["t"], b["t"])
    x, y = a["pieces"], b["pieces"]
    return bool(title and (set(a["forms"]) & set(b["forms"]) or min(len(x), len(y)) >= 5 and len(x & y) > 0.65 * min(len(x), len(y))))


def merge(cards):
    """One card per job: the newest post stays, the others become links."""
    out = []
    for c in cards:
        c.update(pieces=core.pieces(c["text"]), more=[], posts=[c["post"]])
    for c in sorted(cards, key=lambda c: (not c["out"], c["d"] or c["first"][:10], c["first"]), reverse=True):
        twin = next((o for o in out if same(o, c)), None)
        if twin:
            twin["more"].append([c["s"], c["from"]])
            twin["posts"].append(c["post"])
        else:
            out.append(c)
    return out
