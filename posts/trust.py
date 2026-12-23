"""Scam check: warning | confirmed | open. It names what it saw, so that the reader can decide."""
import re
from . import links

GOOGLE = re.compile(r"(?i)g[o0]{2}g[l1]e|(?<![a-z])forms?[.-]?gle|gle[.-]forms?|goog-|docs-form")
REAL = re.compile(r"(?i)(?:^|\.)(?:google\.com|google\.[a-z]{2,3}|google\.co\.[a-z]{2}|google\.com\.[a-z]{2}|forms\.gle|goo\.gl|g\.co|withgoogle\.com|googleblog\.com|googleusercontent\.com|google\.dev|google)$")
NOT = re.compile(r"(?i)\b(?:no|not|never|without|zero|free of|don['’]?t|doesn['’]?t|won['’]?t|beware|scam\w*|fraud\w*|fake)\b[^.\n!]*$")
MONEY = re.compile(r"(?i)\b(?:registration|application|processing|training|joining|onboarding|verification|interview|security|refundable|document(?:ation)?|certificate|course|laptop|kit)\s+(?:fees?|charges?|deposit|amount|payment)\b|"
                   r"\brefundable (?:deposit|amount|fees?)\b|\b(?:pay|send|transfer|deposit) (?:us |a |an |the |of |just |only |rs\.?|inr|₹|\$|€)*\s*\d[\d,.]*[^.\n]{0,40}\b(?:to (?:apply|register|confirm|secure|join|start)|for (?:registration|training|the interview))\b")
PAPERS = re.compile(r"(?i)\baadh?aa?r\b|(?-i:\bPAN\b)(?:\s*(?:card|number|no\b|details|copy)|\W*$|\W*[,&/])|\bbank (?:account|details|statement|passbook)\b|\baccount number\b|\b(?:credit|debit|atm) card (?:number|details|copy|photo)\b|\bcvv\b|\b(?:upi|atm) pin\b|"
                    r"(?-i:\bOTP\b)|\bone[- ]time password\b|\bifsc\b|\bsocial security number\b|(?-i:\bSSN\b)|\bpassport (?:copy|scan|photo|number)\b|\b(?:e-?mail|gmail|google|linkedin) password\b|\bcancell?ed che(?:que|ck)\b")
ASK = re.compile(r"(?i)\b(?:send|share|submit|provide|upload|enter|give|attach|need|required?|bring|fill|e-?mail|dm|whats\s?app|keep ready|details)\b")
CHAT = re.compile(r"(?i)\b(?:contact|message|dm|ping|text|reach|apply|send|share|join|chat|connect|write|cv|resume|call)\b[^.\n]{0,60}\b(?:whats\s?app|telegram)\b|\b(?:whats\s?app|telegram)\b[^.\n]{0,25}(?:\+?\d[\d\s-]{8,}|@\w{4,}|\b(?:number|only|me)\b)")
MAIL = re.compile(r"[\w.+-]+(?:@|\s?\[at\]\s?|\s\(at\)\s)[\w-]+(?:\.|\s?\[dot\]\s?)[\w.-]+")
PRIVATE_MAIL = re.compile(r"(?i)@(?:gmail|googlemail|yahoo|outlook|hotmail|rediffmail|proton(?:mail)?|icloud|ymail)\.")


def fake_google(url):
    """An address that only looks like Google. The part before the first "/" decides, and only its end."""
    h = links.host(url)
    netloc, _, path = url.partition("://")[2].partition("/")
    return bool(not REAL.search(h) and (GOOGLE.search(netloc) or re.search(r"(?i)docs\.google|forms\.gle", path) and not re.search(r"(?i)[?&](?:url|u|to|q|redirect)=", path)))


def money(text):
    return next((m[0] for m in MONEY.finditer(text) if not NOT.search(text[max(0, m.start() - 60):m.start()])), "")


def papers(text, form=False):
    """In a post only when it asks for them: a bank can build credit cards. In a form every question asks."""
    for m in PAPERS.finditer(text):
        near = text[max(0, m.start() - 70):m.end() + 40]
        if not NOT.search(text[max(0, m.start() - 60):m.start()]) and (form or ASK.search(near)):
            return m[0].strip(" ,&/")
    return ""


def check(text, forms, company, on_board="", own_page=False):
    """-> (result, reasons). text: the post itself, without the company's own ad. on_board: the ad stands on the company's own job board.
    own_page: the source has a page for this job with its own way to apply."""
    found, urls = [], links.find(text)
    fake = [links.host(u) for u in urls if fake_google(u)]
    if fake:
        found.append(f"a link looks like Google but leads to {fake[0]}")
    questions = "\n".join(q for f in forms for q in f["ask"])
    inside = "\n".join(f["text"] for f in forms)
    if cost := money(text) or money(inside) or money(questions):
        found.append(f"asks for money: {cost}")
    if paper := papers(questions, form=True) or papers(inside) or papers(text):
        found.append(f"asks for {paper}")
    ways = [u for u in urls if not re.search(r"(?:^|\.)(?:wa\.me|whatsapp\.com|t\.me|telegram\.(?:me|org)|linkedin\.com|lnkd\.in|youtube\.com|instagram\.com|facebook\.com)$", links.host(u))]
    chat = CHAT.search(text) or any(re.search(r"(?:^|\.)(?:wa\.me|t\.me|telegram\.me|whatsapp\.com)$", links.host(u)) for u in urls)
    if chat and not own_page and not ways and not forms and not MAIL.search(text):
        found.append("the only contact is WhatsApp or Telegram")
    if found:
        return "warning", found
    if on_board:
        return "confirmed", [f"the ad stands on the job board of {on_board}"]
    name = lambda s: re.sub(r"(?i)\W+|\b(?:gmbh|ag|se|inc|ltd|limited|pvt|private|llc|technologies|labs?|com|io|ai)\b", "", s.lower())
    for f in forms:
        if f["org"] and name(company) and (name(company) in name(f["org"]) or len(name(f["org"])) > 2 and name(f["org"]) in name(company)):
            return "confirmed", [f"the form belongs to {f['org']}"]
    notes = [f"the form belongs to {f['org']}" for f in forms if f["org"]][:1]
    if PRIVATE_MAIL.search(text):
        notes.append("the contact is a private mail address")
    return "open", notes
