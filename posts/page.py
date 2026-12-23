"""The list for the website. docs/app.js opens it with the password; the format of the lock is in radar/vault.py."""
import collections, json
from radar import core, letter
from radar.mail import line
from . import feeds, fit, links

NAME, BLOCK = "list.page", 65536                                 # filled up to whole blocks: the size of the public file does not tell the number of jobs
FIT = {"strong": 0, None: 1, "possible": 1, "weak": 2}
WEAK = 30                                                        # points of 100
ALWAYS = ["AI engineer", "machine learning engineer", "data scientist", "software engineer"]


def empty():
    return json.dumps({"jobs": [], "added": [], "titles": ALWAYS, "kit": "", "dropped": [], "sources": [], "ai": False, "ai_silent": False})


def group(c):
    """The marks "applied" and "hidden" belong to this name. It stays the same when a post is read again."""
    return f"{fit.plain(c['c'])}|{fit.name(c['t'])}" + ("" if c["c"] else "|" + c["post"])


def key(vault, c):
    return vault.code("page " + group(c))[:16]


def weak(c):
    """Shown only on demand. A post added by hand is always shown."""
    return c["v"] == "long shot" or c["match"] < WEAK


def rank(c):
    return c["trust"][0] == "warning", weak(c), c["abroad"], FIT.get((c.get("ai") or {}).get("fit"), 1), -c["match"], c["id"]


def wanted(c, least):
    """Pasted posts always, the others when they fit or come close."""
    return any(p.startswith("add/") for p in c["posts"]) or not c["out"] and (c["v"] == "good fit" or c["score"] >= least)


def shown(cards, least):
    """Best first, one card per company and title."""
    keep = [c for c in cards if wanted(c, least)]
    seen, out = set(), []
    for c in sorted(keep, key=rank):                             # a mark must belong to one card
        if group(c) not in seen:
            seen.add(group(c))
            out.append(c)
    return out


def titles(p):
    """What to search for: the titles applied to most often, then four that always make sense."""
    count = collections.Counter(fit.name(role) for _, role in p["applied"] if role and not core.STUDENT.search(role))
    often = [t for t, _ in sorted(count.items(), key=lambda x: (-x[1], x[0])) if 1 < len(t.split()) <= 5][:6]
    return list(dict.fromkeys(often + [t.lower() for t in ALWAYS]))[:9]


def entry(vault, name, c, applied):
    safe = lambda u: line(u, 600) if str(u).startswith("https://") else ""
    ai, (result, reasons) = c.get("ai"), c["trust"]
    like, role, firm = c["near"]
    return {"key": key(vault, c), "text": name, "file": f"jobs_{letter.slug(c)}.txt", "title": line(c["t"], 120), "company": line(c["c"], 60), "place": line(c["where"], 120), "spots": c["spots"],
            "date": c["d"], "first": c["first"], "verdict": c["v"], "score": c["match"], "skills": c["own"], "known": [len(c["has"]), len(c["has"]) + len(c["miss"])], "missing": c["missing"],
            "gaps": [line(x, 120) for x in c["why"]] + ([line(w, 100) for w, _ in ai["gaps"]] if ai else []), "notes": [line(x, 120) for x in c["good"]] + ([f"you applied to this company before: {line(applied, 100)}"] if applied else []),
            "visa": c["visa"], "pay": line(c["pay"], 60), "until": line(c["until"], 30), "quote": line(c["quote"], 200), "trust": result, "trust_why": [line(x, 160) for x in reasons], "applied": c["applied"],
            "like": line(f"{role}, {firm}", 130) if like >= 0.5 and firm else "", "also": [line(t, 80) for t in c["also"]][:7], "weak": weak(c), "abroad": c["abroad"], "ai": {"fit": ai["fit"], "summary": line(ai["summary"], 300)} if ai else None, "command": letter.command(c),
            "url": safe(c["u"]), "is_form": links.is_form(c["u"]), "form": bool(c["forms"]), "ask": [line(q, 400) for q in c["ask"]], "post": safe(c["from"]), "source": c["s"],
            "more": [[feeds.NAMES[s], safe(u)] for s, u in c["more"] if safe(u)][:6]}
