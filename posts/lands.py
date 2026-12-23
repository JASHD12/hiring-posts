"""Where is the job? DE, IN, US, XX (another country) and RE: remote work that can be done from Germany or India."""
import re, unicodedata
from radar import core

FILTERS = ("DE", "IN", "US", "RE", "XX")
_us = (r"united states(?: of america)?|u\.s\.(?:a\.?)?|usa|america|(?-i:US(?!\$| ?\$)|SF|NYC|LA|DC)|n\.?y\.?c|san francisco|new york|bay area|silicon valley|seattle|boston|austin|chicago|los angeles|palo alto|"
       r"mountain view|menlo park|sunnyvale|santa clara|san jose|san mateo|san diego|san carlos|redwood city|oakland|berkeley|cupertino|brooklyn|manhattan|denver|boulder|atlanta|dallas|houston|miami|"
       r"philadelphia|pittsburgh|detroit|phoenix|portland|raleigh|durham|nashville|salt lake city|minneapolis|baltimore|cambridge,? ma|washington,? d\.?c|(?:us|u\.s\.) time\s?zones?|(?:east|west) coast")
US = re.compile(rf"(?i)(?<![\w.])(?:{_us})(?!\w)|\b(?:{core.STATES})\b(?!\s*,?\s*(?:tbilisi|country))|,\s*(?-i:{'|'.join(core.STATE_CODES)})\b(?!\s*,?\s*canada)")
OTHER = {"United Kingdom": r"united kingdom|(?-i:UK|GB)|u\.k\.|england|scotland|wales|london|manchester|edinburgh|bristol|glasgow|cambridge(?!,? ma\b)|oxford|belfast",
         "Canada": r"canada|toronto|vancouver|montr[ée]al|ottawa|calgary|quebec|ontario|waterloo|british columbia|alberta", "France": r"france|paris|lyon|toulouse|grenoble|sophia antipolis",
         "Netherlands": r"netherlands|holland|amsterdam|rotterdam|eindhoven|utrecht|delft|the hague|den haag", "Switzerland": r"switzerland|z[üu]rich|geneva|gen[èe]ve|lausanne|basel|bern|zug",
         "Austria": r"austria|vienna|wien|graz|linz|salzburg", "Ireland": r"ireland|dublin|cork|galway", "Spain": r"spain|madrid|barcelona|valencia|m[áa]laga", "Portugal": r"portugal|lisbon|lisboa|porto",
         "Italy": r"italy|milan|milano|rome|roma|turin", "Poland": r"poland|warsaw|krak[óo]w|wroc[łl]aw|gda[ńn]sk", "Sweden": r"sweden|stockholm|gothenburg|malm[öo]", "Denmark": r"denmark|copenhagen|aarhus",
         "Norway": r"norway|oslo|bergen|trondheim", "Finland": r"finland|helsinki|espoo|tampere", "Belgium": r"belgium|brussels|ghent|antwerp|leuven", "Luxembourg": r"luxembourg", "Czechia": r"czech\w*|prague|brno",
         "Romania": r"romania|bucharest|cluj\S*", "Hungary": r"hungary|budapest", "Greece": r"greece|athens|thessaloniki", "Bulgaria": r"bulgaria|sofia(?!\s+antipolis)", "Estonia": r"estonia|tallinn|tartu", "Latvia": r"latvia|riga",
         "Lithuania": r"lithuania|vilnius|kaunas", "Ukraine": r"ukraine|ky[iy]v|lviv", "Turkey": r"turkey|t[üu]rkiye|istanbul|ankara", "Israel": r"israel|tel aviv|haifa|jerusalem",
         "United Arab Emirates": r"united arab emirates|(?-i:UAE)|dubai|abu dhabi|sharjah", "Saudi Arabia": r"saudi arabia|(?-i:KSA)|riyadh|jeddah", "Qatar": r"qatar|doha", "Singapore": r"singapore",
         "Japan": r"japan|tokyo|osaka|kyoto", "South Korea": r"korea|seoul", "China": r"china|beijing|shanghai|shenzhen|hangzhou", "Hong Kong": r"hong kong", "Taiwan": r"taiwan|taipei",
         "Australia": r"australia|sydney|melbourne|brisbane|perth", "New Zealand": r"new zealand|auckland|wellington", "Malaysia": r"malaysia|kuala lumpur", "Indonesia": r"indonesia|jakarta",
         "Thailand": r"thailand|bangkok", "Vietnam": r"vietnam|hanoi|ho chi minh\w*", "Philippines": r"philippines|manila", "Sri Lanka": r"sri lanka|colombo", "Pakistan": r"pakistan|lahore|karachi|islamabad",
         "Bangladesh": r"bangladesh|dhaka", "Nepal": r"nepal|kathmandu", "Brazil": r"brazil|brasil|s[ãa]o paulo", "Mexico": r"(?<!new )mexico", "Argentina": r"argentina|buenos aires", "Colombia": r"colombia|bogot[áa]",
         "Chile": r"chile|santiago", "Latin America": r"latam|latin america|south america", "South Africa": r"south africa|cape town|johannesburg", "Nigeria": r"nigeria|lagos", "Kenya": r"kenya|nairobi", "Egypt": r"egypt|cairo"}
OTHERS = {name: re.compile(rf"(?i)(?<!\w)(?:{rule})(?!\w)") for name, rule in OTHER.items()}
REMOTE = re.compile(r"(?i)\b(?:remote(?:ly)?|work from home|wfh|home[\s-]?office|work from anywhere|fully distributed)\b")
NOT_REMOTE = re.compile(r"(?i)\b(?:not|no|non|isn['’]t)[\s-]+(?:\w+\s+)?remote\b|\bremote\s*[:=]?\s*(?:no|not)\b")
WIDE = re.compile(r"(?i)\b(?:worldwide|world[\s-]wide|global(?:ly)?|anywhere(?! in\b)|europe(?:an union)?|emea|(?-i:EU)|cet|apac|asia)\b")
WIDE_NOT_US = re.compile(r"(?i)\bnorth america\b")


UNKNOWN = "remote, but not from where"


def flat(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def american(rule, names, where):
    """"Berlin, CT" and "Hamburg, NY" are in the US. "Canada, US" names two countries."""
    return rule.sub(lambda m: " , USA " if names.search(m.group("town")) and not core.LAND_NAME.search(m.group("town")) else m[0], where)


def or_remote(where):
    """"Athens, Greece / REMOTE": in the office or from an unknown place. "US; Canada; Remote" and "REMOTE (US)" name the countries to live in."""
    bits = [x.strip(" .,") for x in re.split(r"(?i)[;|/]|\bor\b", where) if x.strip(" .,")]
    country = re.compile(rf"(?i)(?:the )?(?:us|usa|u\.s\.(?:a\.?)?|uk|u\.k\.|united states(?: of america)?|america|{'|'.join(OTHER)})(?: only)?")
    return len(bits) > 1 and any(REMOTE.fullmatch(x) for x in bits) and not any(country.fullmatch(x) for x in bits)


def lands(where):
    """Free text -> (set of FILTERS, note about remote work)"""
    where = NOT_REMOTE.sub(" ", where)
    out, remote = set(), bool(REMOTE.search(where))
    if core.place(where) == "DE":
        out.add("DE")
    rest = core.GERMANY.sub(" ", flat(american(core.US_DE, core.GERMANY, where)))
    if core.place(rest) == "IN":
        out.add("IN")
    rest = core.INDIA.sub(" ", american(core.US_IN, core.INDIA, rest))
    wide = bool(WIDE.search(rest))
    if US.search(rest) or WIDE_NOT_US.search(rest):
        out.add("US")
    if any(rule.search(rest) for rule in OTHERS.values()):
        out.add("XX")
    note = ""
    if any(WIDE.fullmatch(x.strip()) for x in re.split(r"[;|/]", where)):          # "North America; EMEA": a whole region as one of the places
        out.add("RE")
    elif remote or wide and not out:
        if wide or out & {"DE", "IN"}:
            out.add("RE")
        elif not out or or_remote(where):
            out.add("RE")
            note = UNKNOWN
        else:
            note = "remote only inside " + (names(where) if out != {"US"} else "the US")
    return out, note


def names(where):
    """Countries that are neither Germany nor India, as text."""
    found = [n for n, rule in OTHERS.items() if rule.search(flat(where)) or rule.search(where)]
    return ", ".join((["the US"] if US.search(where) else []) + found[:3]) or "that country"


def main(spots):
    """The one place that counts for the rules and the kit command: the easiest one to get."""
    return next((x for x in ("DE", "IN", "RE", "XX", "US") if x in spots), "")
