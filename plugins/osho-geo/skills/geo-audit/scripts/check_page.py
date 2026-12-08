# Modified for osho-geo: checks wrapped in analyze(html) -> dict so collect.py can import them; JSON-LD that is not an object is skipped instead of crashing; a single mainEntity Question (not a list) is accepted; acceptedAnswer: null no longer crashes; the CLI prints the same lines.
# Checks a saved HTML page for an answer-first layout: JSON-LD types, FAQPage shape,
# words between the h1 and the first h2, and table count. Python 3.8+, standard library only.
# Usage: python3 check_page.py page.html
import json, re, sys
from html.parser import HTMLParser


# 2. Words of body text before the first h2 after the h1 (the answer block)
class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.state = 0; self.words = []; self.skip = 0; self.tables = 0
    def handle_starttag(self, tag, a):
        if tag in ("script", "style", "nav", "header"): self.skip += 1
        if tag == "h1" and self.state == 0: self.state = 1
        elif tag == "h2" and self.state == 2: self.state = 3
        if tag == "table": self.tables += 1
    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "header") and self.skip: self.skip -= 1
        if tag == "h1" and self.state == 1: self.state = 2
    def handle_data(self, d):
        if self.state == 2 and not self.skip: self.words += d.split()


def analyze(html):
    # 1. JSON-LD blocks and their types
    types, faq, errors = [], None, []
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try:
            data = json.loads(block)
        except ValueError as e:
            errors.append(str(e))
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        for it in items:
            if not isinstance(it, dict):
                continue
            types.append(it.get("@type"))
            if it.get("@type") == "FAQPage":
                faq = it
    qs = faq.get("mainEntity", []) if faq else []
    qs = [qs] if isinstance(qs, dict) else qs  # schema.org allows a single Question
    ok = bool(faq) and all(isinstance(q, dict) and q.get("@type") == "Question"
                           and (q.get("acceptedAnswer") or {}).get("text") for q in qs)
    p = P(); p.feed(html)
    return {"jsonld_types": types, "jsonld_errors": errors, "faq": bool(faq),
            "faq_questions": len(qs), "faq_valid": ok,
            "words_before_h2": len(p.words), "first_60_words": " ".join(p.words[:60]),
            "tables": p.tables}


if __name__ == "__main__":
    r = analyze(open(sys.argv[1], encoding="utf-8", errors="replace").read())
    for e in r["jsonld_errors"]:
        print("JSON-LD parse error:", e)
    print("JSON-LD types:", r["jsonld_types"])
    if r["faq"]:
        print("FAQPage questions:", r["faq_questions"], "| every Question has acceptedAnswer.text:", r["faq_valid"])
    else:
        print("FAQPage: missing")
    print("Words between the h1 and the first h2:", r["words_before_h2"])
    print("First 60 words:", r["first_60_words"])
    print("Tables on the page:", r["tables"])
