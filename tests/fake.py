"""Runs `posts` with a made-up world instead of the internet: python3 tests/fake.py <world.json> scan"""
import base64, datetime, hashlib, json, os, pathlib, sys, urllib.error
from types import SimpleNamespace
from posts import links, run
from radar import sources, state

os.environ.pop("GH_TOKEN", None)                                 # a test must never write to GitHub, whoever starts it
world = json.loads(pathlib.Path(sys.argv[1]).read_text())
note = open(pathlib.Path(sys.argv[1]).parent / "called.txt", "a")


def page(url):
    print(url, file=note, flush=True)
    data = world["web"].get(url, 404)
    if isinstance(data, int):
        raise urllib.error.HTTPError(url, data, "", {}, None)
    return data


def call(system, url, etag=None, body=None, raw=False):
    data = page(url)
    return (base64.b64decode(data["base64"]) if isinstance(data, dict) and "base64" in data else data.encode() if raw else data), None


def get(url, hosts):
    if links.host(url) not in hosts:
        raise links.Elsewhere(url)
    data = page(url)
    return get(data["to"], hosts) if isinstance(data, dict) else (url, data)


class Claude:
    """Answers with what the world says: world["jobs"] for a post that holds the word, world["fit"] for the second opinion."""
    def __init__(self):
        self.calls = self.read = self.wrote = 0
        self.messages = self

    def parse(self, output_format, messages, **k):
        self.calls += 1
        self.read, self.wrote, text = self.read + 1000, self.wrote + 100, messages[0]["content"]
        print("ASK", output_format.__name__, len(text), file=note, flush=True)
        if world["ai"] == "none":
            raise TypeError
        if output_format.__name__ == "Post":
            jobs = next((v for word, v in world["jobs"].items() if word in text), [])
            return SimpleNamespace(stop_reason="end_turn", parsed_output=output_format(hiring=bool(jobs), jobs=jobs))
        return SimpleNamespace(stop_reason="end_turn", parsed_output=output_format(fit=world["ai"], summary="Made-up answer.", reasons=[{"skill": "Python", "quote": "Experience with Python"}], gaps=[]))


def once(work, folder):
    """Making a key from a password takes half a second on purpose. The made-up password of the tests needs it only once."""
    def made(*a, **k):
        f = folder / hashlib.sha256(repr((work.__name__, a, sorted(k.items()))).encode()).hexdigest()
        if not f.exists():
            f.write_bytes(work(*a, **k))
        return f.read_bytes()
    return made


hashlib.scrypt, hashlib.pbkdf2_hmac = (once(w, pathlib.Path(world["keys"])) for w in (hashlib.scrypt, hashlib.pbkdf2_hmac))
sources.call, links.get, sources.sites.allowed = call, get, lambda url: True
state.now = lambda: datetime.datetime.fromisoformat(world["now"])
if world.get("ai"):
    run.claude = Claude
sys.argv = ["posts"] + sys.argv[2:]
import posts.__main__
