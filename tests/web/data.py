"""A made-up list for the browser test, sealed by the real page code: python3 tests/web/data.py FOLDER"""
import datetime, json, pathlib, sys
sys.path[:0] = [str(pathlib.Path(__file__).parents[2]), str(pathlib.Path(__file__).parents[1])]
import made_up_posts as made
from posts import page
from posts.run import lock
from radar.state import now, stamp

out, v = pathlib.Path(sys.argv[1]), lock("only-for-tests-0123456789-0123456789-abcdef")
TITLES = ["Machine Learning Engineer", "Senior Data Scientist, Search and Ranking for Very Large Catalogues", "<img src=x onerror=window.hacked=1> AI Engineer", "Backend Engineer", "Data Engineer"]
FIRMS = ["Acorn Example", "Birch Example", "", "Cedar Example Technologies", "Maple Example"]
PLACES = [("Bengaluru, India", ["IN"], "IN"), ("Berlin, Germany", ["DE"], "DE"), ("New York, US", ["US"], "EU"), ("Remote, worldwide", ["RE"], "EU"), ("Amsterdam, Netherlands", ["XX"], "EU")]
ago = lambda hours: stamp(now() - datetime.timedelta(hours=hours))


def card(i, **more):
    where, spots, w = PLACES[i % 5]
    verdict = ["good fit", "gap", "unsure", "long shot"][i % 4]
    abroad = spots in (["US"], ["XX"])
    return {"s": ["hn", "hj", "py", "add"][i % 4 if i % 4 < 3 else 0], "b": "x", "id": f"a{i}", "post": f"hn/{i}", "posts": [f"hn/{i}"], "t": TITLES[i % 5] + (f" {i}" if i > 4 else ""), "c": FIRMS[i % 5], "w": w, "spots": spots, "where": where,
            "d": ago(24 * (i % 9))[:10] if i != 5 else "", "first": stamp() if i < 8 else ago(60), "u": "javascript:alert(1)" if i == 4 else made.FORM if i % 6 == 0 else f"https://example.com/{i}", "from": f"https://example.com/post/{i}", "v": verdict,
            "match": 95 - i, "score": 60, "why": {"gap": ["5+ years"], "long shot": ["no visa: only for people who may already work there"]}.get(verdict, []), "good": ["visa not stated"] if abroad else [], "own": ["Python", "Kafka"], "has": ["Python", "Kafka"], "miss": ["Scala"],
            "missing": ["Scala"], "visa": "offered" if i % 10 == 2 else "not stated", "pay": "20-30 LPA" if i % 5 == 0 else "", "until": "15 January" if i == 0 else "", "quote": "", "trust": ["warning", ["asks for money: registration fee"]] if i == 8 else ["confirmed", ["the form belongs to Acorn Example"]] if i % 6 == 0 else ["open", []],
            "abroad": abroad and i % 10 != 2, "also": ["Data Engineer"] if i == 0 else [], "applied": i == 9, "near": (0.8, "Data Engineer", "Oak Example"), "forms": [made.FORM] if i % 6 == 0 else [], "ask": ["Name *", "Years with Python *"] if i % 6 == 0 else [], "more": [["py", "https://www.python.org/jobs/1/"]] if i == 3 else [], "out": None,
            "ai": {"fit": "strong", "summary": "Made-up sentence: strong overlap.", "gaps": [("Scala", "x")]} if i % 7 == 0 else None, **more}


def value(cards, added):
    shown = page.shown(cards, 30)
    names = {c["id"]: f"texts/{v.code(c['id'])}.page" for c in shown}
    for c in shown:
        if c["id"] != "a1":
            (out / names[c["id"]]).write_bytes(v.page_seal(f"{c['t']}\nWe build software. <script>window.hacked=1</script>\n".encode() * 20))
    jobs = [page.entry(v, names[c["id"]], c, "Data Engineer" if c["id"] == "a4" else "") for c in shown]
    return {"jobs": jobs, "added": added, "titles": page.titles({"applied": [("Oak", "Data Engineer"), ("Elm", "Data Engineer")]}), "kit": ago(47)[:10], "dropped": ["Sales Engineer, Acorn Example"], "sources": ["hasjob.co: HTTPError since 2026-12-20"], "ai": True, "ai_silent": False}


(out / "texts").mkdir(parents=True, exist_ok=True)
first = [card(i) for i in range(60)]
old = {"id": "before", "at": ago(3), "head": "A link <b>without</b> text", "keys": [], "say": "This LinkedIn post is from 2026-12-21. LinkedIn does not allow programs to open its posts."}
seal = lambda name, x: (out / name).write_bytes(v.page_seal(json.dumps(x).encode(), page.BLOCK))
seal("list.page", value(first, [old]))
pasted = [card(70 + n, id=f"p{n}", s="add", post="add/1", posts=["add/1"], t=t, c="Acorn Example", v="good fit", why=[], ai=None, spots=["IN"], where="Bengaluru", first=stamp()) for n, t in enumerate(["Pasted ML Engineer", "Pasted Data Engineer"])]
seal("after.page", value(first + pasted, [{"id": "TICKET", "at": stamp(), "head": "We are hiring", "keys": [page.key(v, c) for c in pasted], "say": "2 jobs found."}, old]))
seal("silent.page", {**value(first[:3], []), "ai_silent": True, "sources": [], "dropped": []})
seal("empty.page", json.loads(page.empty()))
(out / "run.json").write_text(json.dumps({"last": stamp()}))
