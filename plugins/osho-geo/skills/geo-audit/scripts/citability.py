#!/usr/bin/env python3
# Modified for osho-geo: standard library only (html.parser instead of requests/bs4), reads HTML instead of fetching a URL, French patterns beside the English ones, paragraphs joined by newlines so the structure bonus is reachable, sentence-opening capitals not counted as proper nouns, SSR hint from fetch_page.py; blocks keep only top-level h1-h4/p/ul/ol/table (nested ones were scored twice), inline text joined with spaces (get_text(strip=True) glued words), noscript/template and role=dialog elements (cookie banners, modals) skipped.
"""
Citability Scorer — Analyzes content blocks for AI citation readiness.
Scores passages based on how likely AI models are to cite them.

Heuristics: passages that are
- 134-167 words long
- Self-contained (extractable without context)
- Fact-rich with specific statistics
- Structured with clear answer patterns

Usage: python3 citability.py page.html   (or - for stdin)
"""

import sys
import json
import re
from html.parser import HTMLParser
from typing import Optional

PROPER_NOUN = re.compile(r"\b[A-ZÀ-Ý][a-zà-ÿ]+(?:\s+[A-ZÀ-Ý][a-zà-ÿ]+)*\b")
def _opens_sentence(text: str, i: int) -> bool:
    """True when only whitespace sits between position i and the text start, a newline or . ! ?"""
    # Walks back over the whitespace only: a regex on text[:i] made long passages quadratic.
    while i > 0 and text[i - 1].isspace():
        if text[i - 1] == "\n":
            return True
        i -= 1
    return i == 0 or text[i - 1] in ".!?"


def count_proper_nouns(text: str) -> int:
    """Capitalised word runs, minus the capital that only opens a sentence."""
    count = 0
    for m in PROPER_NOUN.finditer(text):
        if _opens_sentence(text, m.start()):
            count += len(m.group().split()) > 1  # "Selon Paris Match": the run after the opener counts
        else:
            count += 1
    return count


def score_passage(text: str, heading: Optional[str] = None) -> dict:
    """Score a single passage for AI citability (0-100)."""
    words = text.split()
    word_count = len(words)

    scores = {
        "answer_block_quality": 0,
        "self_containment": 0,
        "structural_readability": 0,
        "statistical_density": 0,
        "uniqueness_signals": 0,
    }

    # === 1. Answer Block Quality (30%) ===
    abq_score = 0

    # Check for definition patterns ("X is...", "X refers to...", "X means...")
    definition_patterns = [
        r"\b\w+\s+is\s+(?:a|an|the)\s",
        r"\b\w+\s+refers?\s+to\s",
        r"\b\w+\s+means?\s",
        r"\b\w+\s+(?:can be |are )?defined\s+as\s",
        r"\bin\s+(?:simple|other)\s+(?:terms|words)\s*,",
        r"\b\w+\s+(?:est|sont)\s+(?:(?:un|une|le|la|les|des)\s|l['’])",
        r"\b\w+\s+(?:désignent|désigne|signifient|signifie|veut\s+dire)\s",
        r"\b\w+\s+(?:se\s+définit|se\s+définissent|est\s+définie?|sont\s+définie?s)\s+comme\s",
        r"\b(?:en\s+d['’]autres\s+termes|autrement\s+dit|en\s+termes\s+simples)\s*,",
    ]
    for pattern in definition_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            abq_score += 15
            break

    # Check if answer appears early (first 60 words)
    first_60_words = " ".join(words[:60])
    if any(
        re.search(p, first_60_words, re.IGNORECASE)
        for p in [
            r"\b(?:is|are|was|were|means?|refers?)\b",
            r"\d+%",
            r"\$[\d,]+",
            r"\d+\s+(?:million|billion|thousand)",
            r"\b(?:est|sont|était|étaient|signifie|signifient|désigne|désignent)\b",
            r"\d+(?:,\d+)?\s%",
            r"\d+(?:[\s.,]\d+)*\s?€",
            r"\d+\s+(?:millions?|milliards?|milliers?)\b",
        ]
    ):
        abq_score += 15

    # Question-based heading bonus
    if heading and heading.endswith("?"):
        abq_score += 10

    # Clear, direct sentence structure
    sentences = re.split(r"[.!?]+", text)
    short_clear_sentences = sum(
        1 for s in sentences if 5 <= len(s.split()) <= 25
    )
    if sentences:
        clarity_ratio = short_clear_sentences / len(sentences)
        abq_score += int(clarity_ratio * 10)

    # Has specific, quotable claim
    if re.search(
        r"(?:according to|research shows|studies? (?:show|indicate|suggest|found)|data (?:shows|indicates|suggests)"
        r"|selon\b|d['’]après\b|(?:les |une |l['’])(?:études?|recherches?|données) (?:montrent|montre|indiquent|indique|suggèrent|suggère|révèlent|révèle))",
        text,
        re.IGNORECASE,
    ):
        abq_score += 10

    scores["answer_block_quality"] = min(abq_score, 30)

    # === 2. Self-Containment (25%) ===
    sc_score = 0

    # Optimal word count (134-167 words)
    if 134 <= word_count <= 167:
        sc_score += 10
    elif 100 <= word_count <= 200:
        sc_score += 7
    elif 80 <= word_count <= 250:
        sc_score += 4
    elif word_count < 30 or word_count > 400:
        sc_score += 0
    else:
        sc_score += 2

    # Low pronoun density (fewer pronouns = more self-contained)
    pronoun_count = len(
        re.findall(
            r"\b(?:it|they|them|their|this|that|these|those|he|she|his|her"
            r"|il|ils|elle|elles|cela|ceci|ça|leur|leurs|ces|celui|celle|ceux|celles)\b",
            text,
            re.IGNORECASE,
        )
    )
    if word_count > 0:
        pronoun_ratio = pronoun_count / word_count
        if pronoun_ratio < 0.02:
            sc_score += 8
        elif pronoun_ratio < 0.04:
            sc_score += 5
        elif pronoun_ratio < 0.06:
            sc_score += 3

    # Contains named entities (proper nouns, brands, specific terms)
    proper_nouns = count_proper_nouns(text)
    if proper_nouns >= 3:
        sc_score += 7
    elif proper_nouns >= 1:
        sc_score += 4

    scores["self_containment"] = min(sc_score, 25)

    # === 3. Structural Readability (20%) ===
    sr_score = 0

    # Sentence count and length distribution
    if sentences:
        avg_sentence_length = word_count / len(sentences)
        if 10 <= avg_sentence_length <= 20:
            sr_score += 8
        elif 8 <= avg_sentence_length <= 25:
            sr_score += 5
        else:
            sr_score += 2

    # Contains list-like structures
    if re.search(r"(?:first|second|third|finally|additionally|moreover|furthermore"
                 r"|\b(?:premièrement|deuxièmement|troisièmement|ensuite|enfin|de plus|en outre|par ailleurs)\b)",
                 text, re.IGNORECASE):
        sr_score += 4

    # Contains numbered items or bullet-like content
    if re.search(r"(?:\d+[\.\)]\s|\b(?:step|tip|point|étape|conseil)\s+\d+)", text, re.IGNORECASE):
        sr_score += 4

    # Paragraph breaks (indicates structure)
    if "\n" in text:
        sr_score += 4

    scores["structural_readability"] = min(sr_score, 20)

    # === 4. Statistical Density (15%) ===
    sd_score = 0

    # Percentages ("12%" and the French "12 %")
    pct_count = len(re.findall(r"\d+(?:[.,]\d+)?\s?%", text))
    sd_score += min(pct_count * 3, 6)

    # Dollar and euro amounts
    dollar_count = len(re.findall(r"\$[\d,]+(?:\.\d+)?(?:\s*(?:million|billion|M|B|K))?", text))
    dollar_count += len(re.findall(r"\d+(?:[\s.,]\d+)*\s?(?:(?:millions?|milliards?|M|Md|k)\s?(?:d['’]euros|€)|€|euros)", text))
    sd_score += min(dollar_count * 3, 5)

    # Other numbers with context
    number_count = len(re.findall(
        r"\b\d+(?:,\d{3})*(?:\.\d+)?\s+(?:users|customers|pages|sites|companies|businesses|people|percent|times|x\b"
        r"|utilisateurs|clients|entreprises|sociétés|personnes|pour\s?cent|fois)",
        text, re.IGNORECASE))
    sd_score += min(number_count * 2, 4)

    # Year references (indicates timeliness)
    year_count = len(re.findall(r"\b20(?:2[3-6]|1\d)\b", text))
    if year_count > 0:
        sd_score += 2

    # Named sources
    source_patterns = [
        r"(?:according to|per|from|by)\s+[A-Z]",
        r"(?:Gartner|Forrester|McKinsey|Harvard|Stanford|MIT|Google|Microsoft|OpenAI|Anthropic)",
        r"\([A-Z][a-z]+(?:\s+\d{4})?\)",
        r"(?:[Ss]elon|[Dd]['’]après)\s+(?:l['’]|les?\s+|la\s+)?[A-ZÀ-Ý]",
    ]
    for pattern in source_patterns:
        if re.search(pattern, text):
            sd_score += 2

    scores["statistical_density"] = min(sd_score, 15)

    # === 5. Uniqueness Signals (10%) ===
    us_score = 0

    # Original data indicators
    if re.search(
        r"(?:our (?:research|study|data|analysis|survey|findings)|we (?:found|discovered|analyzed|surveyed|measured)"
        r"|nos (?:recherches|données|analyses|résultats)|notre (?:recherche|étude|analyse|enquête)"
        r"|nous avons (?:constaté|découvert|analysé|interrogé|mesuré))",
        text,
        re.IGNORECASE,
    ):
        us_score += 5

    # Case study or example indicators
    if re.search(
        r"(?:case study|for example|for instance|in practice|real-world|hands-on"
        r"|étude de cas|par exemple|en pratique|concrètement|sur le terrain)",
        text,
        re.IGNORECASE,
    ):
        us_score += 3

    # Specific tool/product mentions (shows practical experience)
    if re.search(r"(?:using|with|via|through|avec|grâce à)\s+[A-ZÀ-Ý][a-zà-ÿ]+", text):
        us_score += 2

    scores["uniqueness_signals"] = min(us_score, 10)

    # === Calculate total ===
    total = sum(scores.values())

    # Determine grade
    if total >= 80:
        grade = "A"
        label = "Highly Citable"
    elif total >= 65:
        grade = "B"
        label = "Good Citability"
    elif total >= 50:
        grade = "C"
        label = "Moderate Citability"
    elif total >= 35:
        grade = "D"
        label = "Low Citability"
    else:
        grade = "F"
        label = "Poor Citability"

    return {
        "heading": heading,
        "word_count": word_count,
        "total_score": total,
        "grade": grade,
        "label": label,
        "breakdown": scores,
        "preview": " ".join(words[:30]) + ("..." if word_count > 30 else ""),
    }


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr"}


class _Tree(HTMLParser):
    """Keeps the stack of open elements; an end tag closes every element left open inside it."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID:
            self.stack.append(tag)
            self.opened(tag, dict(attrs))

    def handle_endtag(self, tag):
        while tag in self.stack:
            self.closed(self.stack.pop())

    def opened(self, tag, attrs):
        pass

    def closed(self, tag):
        pass


class _Blocks(_Tree):
    """Text of each top-level heading, paragraph, list and table, in page order."""

    SKIP = {"script", "style", "nav", "footer", "header", "aside", "form", "noscript", "template"}
    TARGET = {"h1", "h2", "h3", "h4", "p", "ul", "ol", "table"}

    def __init__(self):
        super().__init__()
        self.elements, self.skip, self.target = [], [], None  # skip: depths of open skipped elements

    def opened(self, tag, attrs):
        if tag in self.SKIP or (attrs.get("role") or "").lower() == "dialog":
            self.skip.append(len(self.stack))
        elif self.target:
            self.target[2].append(" ")
        elif not self.skip and tag in self.TARGET:
            self.target = (tag, len(self.stack), [])

    def closed(self, tag):
        while self.skip and len(self.stack) < self.skip[-1]:
            self.skip.pop()
        if self.target and len(self.stack) < self.target[1]:
            self.flush()
        elif self.target:
            self.target[2].append(" ")

    def handle_data(self, data):
        if self.target and not self.skip:
            self.target[2].append(data)

    def flush(self):
        if self.target:
            tag, _, chunks = self.target
            self.elements.append((tag, " ".join("".join(chunks).split())))
            self.target = None


def analyze_html(html: str) -> dict:
    """Analyze all content blocks of a page's HTML for citability."""
    parser = _Blocks()
    parser.feed(html)
    parser.close()
    parser.flush()

    # Extract content blocks
    blocks = []
    current_heading = "Introduction"
    current_paragraphs = []

    def save():
        # Newlines between paragraphs: the structure bonus looks for them.
        combined = "\n".join(current_paragraphs)
        if len(combined.split()) >= 20:
            blocks.append({"heading": current_heading, "content": combined})

    for tag, text in parser.elements:
        if tag.startswith("h"):
            save()
            current_heading = text
            current_paragraphs = []
        elif text and len(text.split()) >= 5:
            current_paragraphs.append(text)
    save()

    scored = []
    for block in blocks:
        result = score_passage(block["content"], block["heading"])
        result["score"] = result["total_score"]
        scored.append(result)

    scores = sorted((b["score"] for b in scored), reverse=True)
    return {
        "blocks": scored,
        "average": round(sum(scores) / len(scores), 1) if scores else 0.0,
        "top5_average": round(sum(scores[:5]) / len(scores[:5]), 1) if scores else 0.0,
    }


class _Roots(_Tree):
    """Text length inside each framework root element, and outside all of them."""

    ROOT_IDS = {"app", "root", "__next", "__nuxt"}
    HIDDEN = {"head", "script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__()
        self.roots, self.open, self.rest, self.hidden = [], [], 0, 0

    def opened(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        if (attrs.get("id") or "").lower() in self.ROOT_IDS:
            root = {"id": attrs["id"], "text_length": 0}
            self.roots.append(root)
            self.open.append((root, len(self.stack)))

    def closed(self, tag):
        if tag in self.HIDDEN:
            self.hidden -= 1
        while self.open and len(self.stack) < self.open[-1][1]:
            self.open.pop()

    def handle_data(self, data):
        if self.hidden:
            return
        n = len(data.strip())
        for root, _ in self.open:
            root["text_length"] += n
        if not self.open:
            self.rest += n


def ssr_hint(html: str) -> dict:
    """Guess whether the text is in the served HTML ("server") or drawn by JavaScript ("client")."""
    parser = _Roots()
    parser.feed(html)
    parser.close()
    if not parser.roots:
        hint = "unknown"
    elif any(r["text_length"] < 200 for r in parser.roots) and parser.rest < 200:
        hint = "client"
    else:
        hint = "server"
    return {"hint": hint, "roots": parser.roots}


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python3 citability.py <page.html | ->")
        print("Returns JSON with citability analysis for all content blocks.")
        sys.exit(1)

    source = sys.stdin if sys.argv[1] == "-" else open(sys.argv[1], encoding="utf-8", errors="replace")
    html = source.read()
    result = analyze_html(html)
    result["ssr"] = ssr_hint(html)
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
