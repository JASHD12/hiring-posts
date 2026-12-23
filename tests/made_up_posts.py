"""Posts, forms and ads of companies and people that do not exist."""
import json

SKILLS = "Experience with Python, AWS, Docker, Kubernetes, SQL, Kafka, Terraform and React"
LONG = ("We build software for people who care about good work and we would like to do it together with you. " * 5) + f"\n- {SKILLS}\n- 2+ years of professional experience\n"
TWO = f"""Robin Madeupname, Talent Partner at Acorn Example
We are hiring for two roles in Bengaluru, full-time:
1. Machine Learning Engineer
2. Backend Engineer
{LONG}
Apply here: https://forms.gle/madeupShort1
https://www.linkedin.com/posts/robin-madeupname_activity-7540702602854400000-AbCd"""
FORM = "https://docs.google.com/forms/d/e/1FAIpQLSmadeupmadeupmadeup1/viewform"
TITLES = ["Machine Learning Engineer", "Backend Engineer"]


def form(title="Application", text="", ask=(), org=""):
    """The page of a Google Form as far as the program reads it."""
    questions = [[1, q, None, 0, [[2, None, 1]]] for q in ask]
    data = [None, [text, questions, None, None, None, None, None, None, title], "/forms", "file name"]
    return f"<html><script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps(data)};</script>" + (f"<div>This form was created inside of {org}.</div>" if org else "") + "</html>"


def job(title, **more):
    """One job as Claude answers."""
    return {"title": title, "company": "Acorn Example", "places": ["Bengaluru"], "countries": ["IN"], "remote": "no", "remote_from": "", "kind": "full-time", "years": 2, "graduation_years": [], "visa": "not stated",
            "pay": "", "deadline": "", "links": [], "quote": "We are hiring for two roles", **more}
