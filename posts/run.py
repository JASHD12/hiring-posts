"""One run: read the profile, collect posts, read forms and ads, judge, save. The website shows what was saved."""
import base64, collections, concurrent.futures, datetime, hashlib, json, os, threading, time
import yaml
from radar import ai, core, health, letter, sources, state
from radar.mail import line
from radar.match import Match
from radar.state import State, age, stamp
from radar.vault import Locked, Vault
from . import extract, feeds, fit, links, page

health.TEXT.update({
    "Search is failing": "The next good run closes this.",
    "Profile cannot be read": "The search goes on with the last good profile. Is Job Radar still running, and is RADAR_KEY the same in both repositories?",
    "A source is silent": "One of the three sources did not answer for two days. The website says which one."})


def lock(password):
    """The password of Job Radar, but an own key for the website: a stolen page key of one site does not open the other."""
    v = Vault.from_password(password)
    v.page = hashlib.pbkdf2_hmac("sha256", password.strip().encode(), b"hiring-posts/page/v1", 600_000)       # docs/app.js makes the same key
    return v


def setup(vault):
    """Create the branch state. A memory that was locked with another password is replaced."""
    if state.fetch("state") and state.git("show", "refs/remotes/origin/state:radar.pub").decode() == vault.public_text():
        return "memory is there already"
    state.single_commit({"radar.pub": vault.public_text().encode(), page.NAME: vault.page_seal(page.empty().encode(), page.BLOCK)}, "new memory", "state")
    return "memory created"


class Meter:
    """Stands between the questions and the Claude client and counts tokens."""
    def __init__(self, client):
        self.client, self.messages, self.calls, self.read, self.wrote, self.lock = client, self, 0, 0, 0, threading.Lock()

    def parse(self, **k):
        with self.lock:
            self.calls += 1
        r = self.client.messages.parse(**k)
        with self.lock:
            self.read += r.usage.input_tokens
            self.wrote += r.usage.output_tokens
        return r


def claude():
    if not (os.environ.get("ANTHROPIC_API_KEY") or "").strip():
        return None
    import anthropic
    return Meter(anthropic.Anthropic(timeout=40, max_retries=1))


class Run:
    def __init__(self, st, cfg):
        self.st, self.cfg, self.vault, self.client, self.begin = st, cfg, st.vault, claude(), time.time()
        self.status, self.run = st.read_json("status.enc", {}), st.read_json("run.json", {})
        self.posts, self.p = st.read_json("posts.enc", {}), None
        self.seen = self.status.setdefault("seen", {})

    # ---- profile ----
    def profile(self):
        """The accepted profile of Job Radar. When it cannot be read, the last good copy counts."""
        text, bad = None, ""
        try:
            raw, _ = sources.call("", f"https://raw.githubusercontent.com/{os.environ['GITHUB_REPOSITORY'].split('/')[0]}/{self.cfg['profile_from']}/state/profile.enc", raw=True)
            text = self.vault.open(raw).decode()
            core.load(text, part=True)
        except Exception as e:
            text, bad = None, type(e).__name__
        health.alarm("Profile cannot be read", bool(bad))
        if text:
            self.st.write("profile.enc", text)
            if hashlib.sha256(text.encode()).hexdigest()[:12] != self.status.get("kit_id"):
                self.status.update(kit_id=hashlib.sha256(text.encode()).hexdigest()[:12], kit=stamp())
        text = text or self.st.read("profile.enc")
        if not text:
            raise Locked("no profile yet: Job Radar must have an accepted kit, and RADAR_KEY must be the same in both repositories")
        self.p = core.load(text, part=True)
        print("profile:", len(self.p["proof"]), "skills" + (f", the last good copy ({bad})" if bad else ""))

    # ---- collect ----
    def take(self, rows):
        """New posts into the memory. -> their names"""
        new, oldest = [], str((state.now() - datetime.timedelta(days=self.cfg["keep_days"])).date())
        for r in rows:
            k = f"{r['s']}/{r['id']}"
            if k in self.posts or k in self.seen or r["d"] and r["d"] < oldest:
                continue
            self.posts[k] = {**r, "first": stamp()}
            self.seen[k] = stamp()[:10]
            new.append(k)
        return new

    def collect(self):
        was = self.run.setdefault("sources", {})
        for name, minutes in self.cfg["minutes"].items():
            s = was.setdefault(name, {})
            if age(s.get("read")) * 60 < minutes - 5:
                continue
            try:
                rows = feeds.read(name, feeds.newest([p for p in self.posts.values() if p["s"] == name]))
                s.update(read=stamp(), good=stamp(), posts=len(rows))
                s.pop("error", None)
                print(f"{feeds.NAMES[name]}: {len(rows)} read, {len(self.take(rows))} new")
            except Exception as e:                               # one source can never stop the others
                s.update(read=stamp(), error=type(e).__name__)
                s.setdefault("good", stamp())
                print(f"{feeds.NAMES[name]}: not read, {type(e).__name__}")
        health.alarm("A source is silent", any(age(s.get("good")) > 48 for s in was.values()))

    # ---- read more ----
    def forms(self, k):
        """Every Google Form of a post, at most three. A form can close: it is read again after a day."""
        post = self.posts[k]
        had = post.setdefault("forms", {})
        for u in [u for u in links.find(post["text"]) if links.is_form(u)][:3]:
            f = had.get(u)
            if not f or age(f["at"]) > 24 and f["state"] != "closed":
                got = links.form(u)
                had[u] = {**(got if got["state"] == "open" or not f else f if got["state"] == "unread" else {**f, "state": got["state"]}), "at": stamp()}       # what a closed form said stays

    def ads(self, k):
        """The company's own ad behind a link of the post."""
        post = self.posts[k]
        had, want = post.setdefault("ads", {}), []
        titles = [j["t"] for j in (post["x"]["jobs"] if post.get("x") else extract.rules(post, post["text"]))]
        for u in [u for u in links.find(post["text"]) if links.is_ad(u)][:8]:
            whole = links.ad_ref(u) and not links.ad_ref(u)[2]   # the link leads to all jobs of the company: look for each title
            want += [(f"{u}#{t}", u, t) for t in titles[:6]] if whole else [(u, u, "")]
        for name, u, t in want[:10]:
            a = had.get(name)
            if not a or age(a["at"]) > 24 and a["state"] != "gone":
                got = links.ad(u, t)
                had[name] = {**(a if a and got["state"] == "unread" else got), "at": stamp()}

    def read_more(self, keys, stop):
        """Forms first, because Claude reads them together with the post. Then Claude, then the ads."""
        for k in keys:
            if time.time() < stop:
                self.forms(k)
        self.extract([k for k in keys if not self.posts[k].get("x") and not self.posts[k]["t"]], stop)
        for k in keys:
            if time.time() < stop:
                self.ads(k)

    # ---- Claude ----
    def room(self):
        day, n = self.status.get("ai_day") or ["", 0]
        return max(0, self.cfg["ai"]["calls_per_day"] - (n if day == stamp()[:10] else 0))

    def many(self, keys, one, stop):
        """Several questions at a time, within the limit of the day. -> [(key, answer)]. None = no answer."""
        keys = keys[:self.room()]

        def safely(k):
            if time.time() > stop:
                return "late"
            try:
                return one(k)
            except Exception as e:
                print("AI not possible:", type(e).__name__)
        with concurrent.futures.ThreadPoolExecutor(self.cfg["ai"]["parallel"]) as pool:
            out = [(k, a) for k, a in zip(keys, pool.map(safely, keys)) if a != "late"]
        if any(a is not None for _, a in out):
            self.status.pop("ai_bad", None)
        elif out:
            self.status.setdefault("ai_bad", stamp())
        c, day = self.client, self.status.get("ai_day") or ["", 0]
        month = self.status.setdefault("ai_use", {}).setdefault(stamp()[:7], [0, 0, 0])
        month[:] = [month[0] + c.calls, month[1] + c.read, month[2] + c.wrote]
        self.status["ai_day"] = [stamp()[:10], (day[1] if day[0] == stamp()[:10] else 0) + c.calls]
        c.calls = c.read = c.wrote = 0
        return out

    def later(self, rec):
        """After a failure the next try comes 15 minutes later, then the wait doubles, up to a day."""
        tries = rec.get("no") or [0, ""]
        return tries[0] and age(tries[1]) < min(24, 0.2 * 2 ** (tries[0] - 1))

    def extract(self, keys, stop):
        """Until Claude has read a post, the rules in extract.py count."""
        if not self.client:
            return
        wanted = [k for k in keys if not self.later(self.posts[k])]
        for k, a in self.many(wanted, lambda k: extract.ask(self.client, self.cfg["ai"]["model"], fit.full_text(self.posts[k], self.live(k), None)), stop):
            post = self.posts[k]
            if a:
                post["x"] = a
                post.pop("no", None)
            else:
                post["no"] = [(post.get("no") or [0])[0] + 1, stamp()]

    def live(self, k):
        return [f for f in self.posts[k].get("forms", {}).values() if f["state"] == "open"]       # Claude reads the others only in the post

    def second(self, cards, stop, only=None):
        """The second opinion of Claude, kept until the profile changes what matters for this job. only: ask about no other card"""
        known = self.status.setdefault("opinions", {})
        new, wanted = {}, {}
        for c in cards:
            k = self.vault.code("ai " + page.group(c) + ai.basis(self.p, c))[:16]
            if k in known:
                new[k] = known[k]
                c["ai"] = known[k].get("a")
            elif page.wanted(c, self.cfg["least_score"]) and c["v"] != "long shot" and c["trust"][0] != "warning" and (only is None or c in only):
                wanted[k] = c
        if self.client:
            ready = [k for k in wanted if not self.later((self.status.get("ai_no") or {}).get(k, {}))]
            none = {k: v for k, v in (self.status.get("ai_no") or {}).items() if k in wanted or only is not None}
            for k, a in self.many(ready, lambda k: ai.ask(self.client, self.cfg["ai"]["model"], self.p, wanted[k]["t"], wanted[k]["text"]), stop):
                if a:
                    new[k] = {"a": a}
                    wanted[k]["ai"] = a
                    none.pop(k, None)
                else:
                    none[k] = {"no": [(none.get(k, {}).get("no") or [0])[0] + 1, stamp()]}
            self.status["ai_no"] = none
        self.status["opinions"] = new

    # ---- judge ----
    def cards(self):
        """All stored posts judged from the beginning: a new kit or a new rule needs no extra step."""
        today, days, out = state.now().date(), self.cfg["keep_days"], []
        applied = collections.defaultdict(set)
        for company, role in self.p["applied"]:
            applied[fit.plain(company)].add(role)
        saved = [set(x) for x in self.p.get("ads", [])]
        for k, post in self.posts.items():
            found = fit.jobs(post, lambda title, company: core.title_out(self.p, title, company))
            if not found and post["s"] == "add":
                found = [self.nameless(post)]
            out += [fit.card(self.p, k, post, n, *x, today, days) for n, x in enumerate(found)]
        out = fit.merge(out)
        fine = [c for c in out if not c["out"]]
        wished = [("", t) for t in self.cfg["wanted_titles"] for _ in range(3)]            # the order looks at the three nearest titles
        match = Match({**self.p, "applied": self.p["applied"] + wished}, fine or out)
        for c in out:
            c["match"], c["near"] = fit.points(match, c)
            c["missing"] = sorted(c["miss"], key=lambda s: (-self.p["df"][s], s))[:6]
            roles = applied.get(fit.plain(c["c"]), set()) if c["c"] else set()
            c["before"] = ", ".join(sorted(r for r in roles if r)[:3])
            c["applied"] = bool(roles) and any(len(c["pieces"] & ad) > 0.65 * min(len(c["pieces"]), len(ad)) for ad in saved if min(len(c["pieces"]), len(ad)) >= 5)
        return fit.together(out)

    def nameless(self, post):
        """A pasted post is never dropped, also when no job was found in it."""
        forms = list(post.get("forms", {}).values())
        text = fit.full_text(post, forms, None)
        title = next((f["title"] for f in forms if f["title"]), "") or "Post without a job title"
        firm = next((f["org"] for f in forms if f["org"]), "")
        ended = extract.closed(post["text"]) or bool(forms) and not fit.live(forms) or bool(post.get("ads")) and all(a["state"] == "gone" for a in post["ads"].values())
        return {"t": line(title, 120), "c": firm, "w": extract.spots(text), "cc": [], **extract.facts(title, text)}, forms, None, "closed" if ended else ""

    # ---- save ----
    def save(self, cards):
        limit = lambda days: str((state.now() - datetime.timedelta(days=days)).date())
        for k in [k for k, r in self.posts.items() if r["first"][:10] < limit(self.cfg["keep_days"])]:
            del self.posts[k]
        self.status["seen"] = {k: d for k, d in self.seen.items() if d >= limit(120)}
        on_page = page.shown(cards, self.cfg["least_score"])
        texts = {c["post"] + "|" + c["id"]: self.st.text_name(c["post"] + "|" + c["id"]) for c in on_page}
        for c in on_page:
            self.st.write(texts[c["post"] + "|" + c["id"]], f"{c['t']}\n{c['text']}")
        for name in self.st.names("texts"):
            if name not in texts.values():
                self.st.delete(name)
        day = stamp()[:10]
        lost = sorted((c for c in cards if c["out"] in ("title", "other technology", "spoken language") and c["s"] != "add"), key=lambda c: self.vault.code(day + c["post"] + c["id"]))[:10]
        bad = [f"{feeds.NAMES[n]}: {s['error']} since {s.get('good', '')[:10]}" for n, s in self.run.get("sources", {}).items() if s.get("error")]
        value = {"jobs": [page.entry(self.vault, texts[c["post"] + "|" + c["id"]], c, c["before"]) for c in on_page], "added": self.status.get("added", []), "titles": page.titles(self.p), "kit": (self.status.get("kit") or "")[:10],
                 "dropped": [line(f"{c['t']}, {c['c'] or 'no company'}", 120) for c in lost], "sources": bad, "ai": bool(self.client),
                 "ai_silent": bool(self.client and self.status.get("ai_bad") and age(self.status["ai_bad"]) > 3)}
        self.run["last"] = stamp()
        for name, v in (("posts.enc", self.posts), ("status.enc", self.status), ("run.json", self.run)):
            self.st.write_json(name, v)
        self.st.write(page.NAME, json.dumps(value, ensure_ascii=False, sort_keys=True), page.BLOCK)
        if self.run.get("clean") != day:
            self.run["clean"] = day
            self.st.write_json("run.json", self.run)
            self.st.squash()                                     # deleted texts leave the history too
        else:
            self.st.push()
        return on_page

    # ---- one pasted post ----
    def paste(self, box):
        """box: base64 of a text locked with the page key. The text comes from the owner, its content from strangers."""
        try:
            note = json.loads(self.vault.page_open(base64.b64decode(box, validate=True)))
            text, ticket = str(note["text"])[:40000].strip(), str(note["id"])[:40]
        except (ValueError, KeyError, TypeError, AttributeError, Locked):
            raise Locked("the pasted text cannot be read: open the site with the password of this repository") from None
        urls = links.find(text)
        rest = text
        for u in urls:
            rest = rest.replace(u, " ").replace(u.partition("://")[2], " ")
        source, day = next((u for u in urls if links.is_linkedin(u)), ""), next((d for d in map(links.posted, urls) if d), "")
        useful = [u for u in urls if links.is_form(u) or links.is_ad(u)]
        self.status.setdefault("added", [])
        result = {"id": ticket, "at": stamp(), "head": line(rest, 90) or line(urls[0] if urls else "", 90), "keys": [], "say": ""}
        if len(rest.split()) < 5 and not useful:
            result["say"] = (f"This LinkedIn post is from {day}. " if day else "") + ("LinkedIn does not allow programs to open its posts. Please paste the text of the post or the link of its form." if source
                                                                                     else "This site is not opened by the program. Please paste the text of the post." if urls else "Too little text. Please paste the whole post.")
            return result, None
        k = "add/" + self.vault.code("post " + " ".join(core.words(text)))[:12]
        if k not in self.posts:
            self.posts[k] = {**feeds.post("add", k[4:], source or next(iter(useful or urls), ""), text, day), "first": stamp()}
        if len(rest.split()) < 5 and not any(links.is_form(u) for u in useful):       # only the link of a company's ad
            a = links.ad(useful[0])
            self.posts[k].update(t=line(a["title"], 160), w=a["where"], c=line(a["board"], 60) if a["title"] else "")
        return result, k

    def told(self, result, k, cards):
        """What the tab "Add" says about this post."""
        mine = [c for c in cards if k in c["posts"]]
        forms = {f["state"] for f in self.posts[k].get("forms", {}).values()}
        result["keys"] = [page.key(self.vault, c) for c in mine]
        old = sum(len(c["posts"]) > 1 for c in mine)
        say = [f"{len(mine)} job{'' if len(mine) == 1 else 's'} found."]
        say += ["Already in your list from another post."] if old else []
        say += ["The form is closed."] if forms & {"closed", "gone"} else ["The form opens only after a Google login, so its questions are missing."] if "login" in forms else ["The form could not be read."] if "unread" in forms else []
        result["say"] = " ".join(say)


def main(mode):
    if not (os.environ.get("RADAR_KEY") or "").strip() and os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        return print("not set up yet: the secret RADAR_KEY is missing")
    vault = lock(os.environ.get("RADAR_KEY") or "")
    if mode == "setup":
        return print(setup(vault))
    with open("config.yaml", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    r = Run(State.load(vault), cfg)
    r.profile()
    stop, result, k = r.begin + cfg["seconds"], None, None
    if mode == "paste":
        result, k = r.paste(os.environ.get("POST") or "")
        r.read_more([k] if k else [], stop)
    else:
        r.collect()
        newest = sorted(r.posts, key=lambda k: r.posts[k]["d"] or r.posts[k]["first"], reverse=True)
        r.read_more(sorted(newest, key=lambda k: (r.posts[k]["s"] != "add", "ads" in r.posts[k])), stop)
    cards = r.cards()
    r.second(cards, stop, None if mode != "paste" else [c for c in cards if k in c["posts"]])
    if k:
        r.told(result, k, cards)
    if result:
        r.status["added"] = ([result] + [x for x in r.status["added"] if x["id"] != result["id"]])[:10]
    on_page = r.save(cards)
    count = collections.Counter(c["v"] for c in on_page)
    print(f"{len(r.posts)} posts, {len(cards)} jobs, {len(on_page)} on the page: " + ", ".join(f"{count[v]} {v}" for v in ("good fit", "gap", "unsure", "long shot")))
    use = r.status.get("ai_use", {}).get(stamp()[:7], [0, 0, 0])
    print(f"AI this month: {use[0]} calls, about ${use[1] * 1e-7 + use[2] * 5e-7:.2f}" if r.client else "AI: no key")
    health.alarm("Search is failing", False)
    if os.environ.get("GH_TOKEN"):
        health.keep_timer()
