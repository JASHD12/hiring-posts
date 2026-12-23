"""Whole runs with a made-up web, a git server on this computer and a made-up kit."""
import base64, datetime, functools, json, os, pathlib, re, shutil, subprocess, sys
import pytest

HERE = pathlib.Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import made_up_posts as made
from made_up_kit import make
from posts import run
from radar import core
from radar.vault import Vault

lock, sealer = functools.cache(run.lock), functools.cache(Vault.from_password)       # making a key takes half a second
KEY = "only-for-tests-0123456789-0123456789-abcdef"
PRIVATE = ["madeup", "acorn", "birch", "cedar", "maple", "python", "kafka", "backend engineer", "machine learning engineer", "data engineer", "good work", "bengaluru", "forms.gle", "docs.google", "made-up answer"]
PROFILE = "https://raw.githubusercontent.com/owner/job-radar/state/profile.enc"
HN = "https://hn.algolia.com/api/v1/search_by_date"


@pytest.fixture(scope="session")
def kit(tmp_path_factory):
    return core.save(core.profile(core.read_kit(str(make(tmp_path_factory.mktemp("kit"))))))


class World:
    def __init__(self, top, kit, keys):
        self.top, self.kit, self.keys, self.logs, self.web, self.hn = top, kit, keys, "", {}, {}
        self.now = datetime.datetime(2026, 12, 22, 8, 23, tzinfo=datetime.timezone.utc)
        self.git(["init", "-q", "--bare", str(top / "server.git")], top)
        self.repo = top / "repo"
        self.repo.mkdir()
        self.git(["init", "-q", "-b", "main"])
        self.git(["remote", "add", "origin", str(top / "server.git")])
        shutil.copy(HERE.parent / "config.yaml", self.repo)
        self.web = {"https://hasjob.co/feed": '<feed xmlns="http://www.w3.org/2005/Atom"></feed>', "https://www.python.org/jobs/feed/rss/": "<rss><channel></channel></rss>"}
        self.post(1, f"Acorn Example | Backend Engineer | Berlin | Full-time\n{made.LONG}\nhttps://jobs.ashbyhq.com/acorn")
        self.post(2, f"Birch Example | Data Engineer | New York, US | Full-time\nWe do not sponsor visas.\n{made.LONG}")
        self.post(3, "Cedar Example | Sales Manager | Berlin | Full-time\nSell things.")
        self.post(4, "A question about post 1", parent=1)

    def git(self, args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.repo, check=True, capture_output=True).stdout

    def post(self, i, text, parent=99, day="2026-12-20"):
        self.hn[i] = {"objectID": str(i), "parent_id": parent, "comment_text": "<p>".join(text.split("\n")), "created_at": day + "T08:00:00Z"}

    def run(self, mode="normal", hours=1, code=0, key=KEY, env=(), **extra):
        self.now += datetime.timedelta(hours=hours)
        web = {PROFILE: {"base64": base64.b64encode(sealer(KEY).seal(self.kit.encode())).decode()}, f"{HN}?query=hiring&tags=story,author_whoishiring&hitsPerPage=10": {"hits": [{"objectID": "98", "title": "Ask HN: Who wants to be hired?"}, {"objectID": "99", "title": "Ask HN: Who is hiring? (December 2026)"}]}}
        for since in ("0", str(int(datetime.datetime(2026, 12, 19).timestamp()))):          # the first reading, then from the last day on
            web[f"{HN}?tags=comment,story_99&numericFilters=created_at_i%3E{since}&hitsPerPage=1000"] = {"hits": list(self.hn.values())}
        world = self.top / "world.json"
        world.write_text(json.dumps({"web": {**web, **self.web}, "now": self.now.isoformat(), "keys": str(self.keys), **extra}))
        clean = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "ANTHROPIC_API_KEY", "RADAR_SHOW", "GITHUB_API_URL")}
        r = subprocess.run([sys.executable, HERE / "fake.py", world, "scan"], cwd=self.repo, capture_output=True, text=True, timeout=100,
                           env={**clean, "RADAR_KEY": key, "MODE": mode, "GITHUB_REPOSITORY": "owner/hiring-posts", "TZ": "UTC", **dict(env), "PYTHONPATH": os.pathsep.join([str(HERE.parent), *map(os.path.abspath, filter(None, sys.path))])})
        self.logs += r.stdout + r.stderr
        assert r.returncode == code, r.stdout + r.stderr
        return r.stdout + r.stderr

    def paste(self, text, ticket="t1", **more):
        """The same steps as seal() in docs/app.js."""
        self.run("paste", env={"POST": base64.b64encode(lock(KEY).page_seal(json.dumps({"id": ticket, "text": text}).encode(), 2048)).decode()}, hours=0.02, **more)
        got = self.page()
        return next(a for a in got["added"] if a["id"] == ticket), {j["key"]: j for j in got["jobs"]}

    def called(self):
        f = self.top / "called.txt"
        out = f.read_text().splitlines() if f.exists() else []
        f.unlink(missing_ok=True)
        return out

    def show(self, name):
        return self.git(["show", "state:" + name], self.top / "server.git")

    def page(self):
        return json.loads(lock(KEY).page_open(self.show("list.page")))


@pytest.fixture(scope="session")
def keys(tmp_path_factory):
    return tmp_path_factory.mktemp("keys")


@pytest.fixture
def world(tmp_path, kit, keys):
    return World(tmp_path, kit, keys)


@pytest.fixture
def ready(world):
    world.run("setup")
    return world


def by_title(w):
    return {j["title"]: j for j in w.page()["jobs"]}


def test_normal_life(ready):
    w = ready
    assert w.page()["jobs"] == [] and "memory is there already" in w.run("setup")
    out = w.run()
    assert re.search(r"profile: \d+ skills", out) and "Hacker News: 3 read, 3 new" in out and "hasjob.co: 0 read" in out and "python.org: 0 read" in out
    jobs = by_title(w)
    assert set(jobs) == {"Backend Engineer", "Data Engineer"} and jobs["Backend Engineer"]["verdict"] == "good fit" and jobs["Data Engineer"]["verdict"] == "long shot" and jobs["Data Engineer"]["visa"] == "refused"
    assert w.page()["dropped"] == ["Sales Manager, Cedar Example"] and w.page()["kit"] == "2026-12-22" and w.page()["ai"] is False
    text = lock(KEY).page_open(w.show(jobs["Backend Engineer"]["text"])).decode()
    assert text.startswith("Backend Engineer\n") and "good work" in text
    w.called()
    keys = {j["key"] for j in jobs.values()}
    w.post(5, f"Maple Example | Machine Learning Engineer | Pune | Full-time\n{made.LONG}", day="2026-12-22")
    out = w.run()
    seen = w.called()
    assert "Hacker News: 4 read, 1 new" in out and not any("hasjob" in u or "python.org" in u for u in seen)          # the small ones only every six hours
    jobs = by_title(w)
    assert len(jobs) == 3 and keys < {j["key"] for j in jobs.values()} and jobs["Machine Learning Engineer"]["first"] > jobs["Backend Engineer"]["first"]
    w.run(hours=24 * 29)
    assert set(by_title(w)) == {"Machine Learning Engineer"} and len(w.git(["ls-tree", "-r", "--name-only", "state", "texts"], w.top / "server.git").split()) == 1
    assert int(w.git(["rev-list", "--count", "state"], w.top / "server.git")) == 1      # once a day the history goes, with the deleted texts


def test_pasted_form(ready):
    w = ready
    w.run()
    w.called()
    w.web.update({"https://forms.gle/madeupShort1": {"to": made.FORM}, made.FORM: made.form("Machine Learning Engineer, Birch Example", f"Full-time in Pune.\n{made.LONG}", ["Name", "Notice period"], "Birch Example")})
    a, jobs = w.paste("https://forms.gle/madeupShort1")
    j = jobs[a["keys"][0]]
    assert a["say"] == "1 job found." and (j["title"], j["company"], j["trust"], j["url"], j["is_form"], j["source"]) == ("Machine Learning Engineer", "Birch Example", "confirmed", made.FORM, True, "add") and j["ask"] == ["Name *", "Notice period *"]
    assert not any("algolia" in u or "hasjob" in u for u in w.called())                 # a pasted post does not wait for the sources
    w.web[made.FORM.replace("viewform", "closedform")] = "<html>"
    w.web["https://forms.gle/madeupShort1"] = {"to": made.FORM.replace("viewform", "closedform")}
    w.run(hours=25)
    assert next(j for j in w.page()["jobs"] if j["key"] == a["keys"][0])["verdict"] == "long shot"               # stays, and the card says why


def test_pasted_post(ready):
    w = ready
    w.web.update({"https://forms.gle/madeupShort1": 401})
    a, jobs = w.paste(made.TWO)
    assert a["say"] == "2 jobs found. The form opens only after a Google login, so its questions are missing." and sorted(jobs[k]["title"] for k in a["keys"]) == sorted(made.TITLES)
    assert all(j["url"] == "https://forms.gle/madeupShort1" and j["post"].startswith("https://www.linkedin.com/") for j in jobs.values())
    again, jobs2 = w.paste(made.TWO, "t2")
    assert set(again["keys"]) == set(a["keys"]) and len(jobs2) == len(jobs)              # the same text twice is one post
    odd, jobs = w.paste("We want a Sales Manager in Pune, full-time. Write to hr@acorn.example please.", "t3")
    assert len(odd["keys"]) == 1 and jobs[odd["keys"][0]]["verdict"] == "long shot"       # never dropped
    seen = w.called()
    assert not any("linkedin" in u or "lnkd" in u for u in seen)


def test_only_a_linkedin_link(ready):
    n = int(datetime.datetime(2026, 12, 21, 9, tzinfo=datetime.timezone.utc).timestamp() * 1000) << 22
    a, jobs = ready.paste(f"https://www.linkedin.com/posts/robin_activity-{n}-AbCd")
    assert "from 2026-12-21" in a["say"] and "Please paste the text" in a["say"] and a["keys"] == [] and not jobs
    assert not any("linkedin" in u for u in ready.called())
    assert "not opened by the program" in ready.paste("https://example.com/job", "t2")[0]["say"] and "Too little text" in ready.paste("hello", "t3")[0]["say"]


def test_only_the_link_of_an_ad(ready):
    i = "01234567-89ab-cdef-0123-456789abcdef"
    ready.web["https://api.ashbyhq.com/posting-api/job-board/acorn"] = {"jobs": [{"id": i, "title": "Backend Engineer", "location": "Munich", "address": {"postalAddress": {"addressCountry": "Germany"}}, "publishedAt": "2026-12-20", "jobUrl": f"https://jobs.ashbyhq.com/acorn/{i}",
                                                                                     "descriptionHtml": made.LONG, "employmentType": "FullTime"}]}
    a, jobs = ready.paste(f"https://jobs.ashbyhq.com/acorn/{i}")
    j = jobs[a["keys"][0]]
    assert (j["title"], j["trust"], j["spots"], j["verdict"], j["url"]) == ("Backend Engineer", "confirmed", ["DE"], "good fit", f"https://jobs.ashbyhq.com/acorn/{i}")


def test_claude_reads_and_judges(ready):
    w = ready
    w.web.update({"https://forms.gle/madeupShort1": {"to": made.FORM}, made.FORM: made.form()})
    more = {"ai": "strong", "jobs": {"two roles": [made.job("Machine Learning Engineer"), made.job("Backend Engineer", pay="invented")], "Birch": [made.job("Data Engineer", company="Birch Example", places=["New York"], countries=["US"], visa="refused", quote="")],
                                       "Berlin": [made.job("Backend Engineer", places=["Berlin"], countries=["DE"], quote="")]}}
    out = w.run(**more)
    asked = [x for x in w.called() if x.startswith("ASK")]
    jobs = by_title(w)
    assert len([x for x in asked if "Post" in x]) == 3 and len([x for x in asked if "Answer" in x]) == 1 and "AI this month: 4 calls" in out        # no question about a long shot
    assert jobs["Backend Engineer"]["ai"] == {"fit": "strong", "summary": "Made-up answer."} and jobs["Data Engineer"]["ai"] is None and w.page()["ai"] is True
    w.run(**more)
    assert not [x for x in w.called() if x.startswith("ASK")]                              # every answer is kept
    a, jobs = w.paste(made.TWO, **more)
    assert len(a["keys"]) == 2 and all(jobs[k]["ai"]["fit"] == "strong" and not jobs[k]["pay"] for k in a["keys"])


def test_claude_is_silent(ready):
    w = ready
    more = {"ai": "none", "jobs": {}}
    w.run(**more)
    assert set(by_title(w)) == {"Backend Engineer", "Data Engineer"} and w.page()["ai_silent"] is False                 # the rules go on alone
    first = len([x for x in w.called() if x.startswith("ASK")])
    w.run(hours=0.1, **more)
    assert first == 4 and not [x for x in w.called() if x.startswith("ASK")]                # it waits before the next try
    w.run(hours=4, **more)
    assert w.page()["ai_silent"] is True


def test_limit_of_the_day(ready):
    f = ready.repo / "config.yaml"
    f.write_text(f.read_text().replace("calls_per_day: 300", "calls_per_day: 2"))
    more = {"ai": "strong", "jobs": {}}
    ready.run(**more)
    ready.run(**more)
    assert len([x for x in ready.called() if x.startswith("ASK")]) == 2


def test_a_source_fails(ready):
    ready.web["https://hasjob.co/feed"] = 403
    ready.web["https://www.python.org/jobs/feed/rss/"] = "<broken"
    out = ready.run()
    assert "hasjob.co: not read, HTTPError" in out and "python.org: not read, ParseError" in out and len(ready.page()["jobs"]) == 2 and len(ready.page()["sources"]) == 2


def test_profile_cannot_be_read(ready):
    ready.run()
    ready.web[PROFILE] = 404
    assert "the last good copy (HTTPError)" in ready.run() and len(ready.page()["jobs"]) == 2


def test_clear_messages(world):
    assert "start the workflow once with mode setup" in world.run(code=1)
    world.run("setup")
    assert "RADAR_KEY does not belong to this memory" in world.run(code=1, key=KEY + "x")
    assert "not set up yet" in world.run(key="", env={"GITHUB_EVENT_NAME": "schedule"})
    world.web[PROFILE] = 404
    assert "no profile yet" in world.run(code=1)
    del world.web[PROFILE]
    assert "the pasted text cannot be read" in world.run("paste", code=1, env={"POST": "bm90IGxvY2tlZA=="})


def test_nothing_private_in_public(ready):
    w = ready
    more = {"ai": "possible", "jobs": {"two roles": [made.job(t) for t in made.TITLES], "Berlin": [made.job("Backend Engineer", places=["Berlin"], countries=["DE"], quote="")]}}
    w.web.update({"https://forms.gle/madeupShort1": {"to": made.FORM}, made.FORM: made.form("Robin Madeupname asks", made.LONG, ["Name"])})
    w.run(**more)
    w.paste(made.TWO, **more)
    w.web["https://hasjob.co/feed"] = "Acorn Example <broken"
    w.run(hours=7, **more)
    w.run(code=1, key=KEY + "x")
    server = w.top / "server.git"
    names = w.git(["ls-tree", "-r", "--name-only", "state"], server).decode().split()
    public = w.logs.replace("python.org", "") + "".join(names) + w.show("run.json").decode() + w.git(["log", "--format=%an %ae %s %b", "state"], server).decode()
    assert not [x for x in PRIVATE if x in public.lower()] and KEY not in public and "Traceback" not in public
    assert {n.rpartition(".")[2] for n in names} == {"enc", "page", "json", "pub"} and [n for n in names if n.endswith(".json")] == ["run.json"]
    for n in names:                                              # locked files hold no readable word
        raw = w.show(n).lower()
        assert not [x for x in PRIVATE if x.encode() in raw], n
