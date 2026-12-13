"""Context-aware brand mention and recommendation detection.

A keyword match alone is never treated as a recommendation. The detector looks
at the sentence around each mention, attributes recommendation or warning cues
to the nearest brand (so "X is the best, while Y is cheaper" credits only X),
checks for negation, and reads ranked or bulleted lists. Every classification
carries a confidence level, a plain-language reason and the evidence snippets,
and the user can override it in the interface.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from config.lexicons import RECOMMEND_CUES
from utils.text import snippet_around
from utils.urls import hostname, registrable_domain, same_site

CUE_WINDOW = 110  # characters between a cue and the brand it is credited to
EXTRA_CUES = [
    r"\bwe recommend\b", r"\bhighly (?:rated|regarded|recommended)\b", r"\bworth considering\b", r"\bstrong (?:option|contender|choice)\b",
    r"\bbest[- ]suited\b", r"\bwell[- ]suited\b", r"\bstandout\b", r"\bfavou?rite\b", r"\btop[- ]rated\b", r"\bfirst choice\b",
    r"\bwidely (?:used|trusted|recommended)\b", r"\bgood (?:choice|option|fit)\b", r"\bsolid (?:choice|option)\b",
]
NEGATIVE_CUES = [
    r"\b(?:do not|don't|would not|wouldn't|can't|cannot|not)\s+(?:\w+\s+){0,2}recommend", r"\bnot recommended\b", r"\bavoid\b",
    r"\bnot (?:the )?(?:best|ideal|right|a good|a great|suitable|worth)\b", r"\bfalls? short\b", r"\bless suitable\b",
    r"\bpoor (?:choice|option|fit)\b", r"\bnot (?:a )?(?:top|strong) (?:pick|choice|option)\b", r"\bworse than\b", r"\bhas been criticis[e]?d\b",
]
LIST_INTRO_CUES = [re.compile(p, re.I) for p in (r"\bbest\b", r"\btop\b", r"\brecommend", r"\bleading\b", r"\bpopular\b", r"\bhighest[- ]rated\b")]
_POS = [re.compile(p, re.I) for p in [*RECOMMEND_CUES, *EXTRA_CUES]]
_NEG = [re.compile(p, re.I) for p in NEGATIVE_CUES]
_LIST_LINE = re.compile(r"^\s*(?:(?:\d{1,2}[.)])|[-*•])\s+(.*)$")
_SENT_SPLIT = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]?[A-Z0-9#$*])|\n+")


@dataclass
class Subject:
    name: str
    kind: str = "target"  # target | competitor
    aliases: list[str] = field(default_factory=list)
    domain: str = ""
    competitor_id: Optional[int] = None

    def terms(self) -> list[str]:
        out, seen = [], set()
        for t in [self.name, *self.aliases]:
            t = (t or "").strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        return out


@dataclass
class MentionResult:
    subject_name: str
    subject_type: str
    competitor_id: Optional[int]
    mentioned: bool = False
    mention_type: str = "absent"  # absent | mentioned | listed | recommended | discouraged
    count: int = 0
    first_position_pct: Optional[float] = None
    list_rank: Optional[int] = None
    confidence: str = ""
    reason: str = ""
    evidence: list[str] = field(default_factory=list)


def compile_subject(subj: Subject) -> re.Pattern | None:
    parts = []
    for t in subj.terms():
        esc = re.escape(t).replace(r"\ ", r"[\s\-]+")
        parts.append(esc)
    host = hostname(subj.domain) if subj.domain else ""
    if host:
        parts.append(re.escape(host))
    if not parts:
        return None
    parts.sort(key=len, reverse=True)
    body = "(?:" + "|".join(parts) + ")"
    flags = 0 if all(len(t) <= 3 for t in subj.terms()) else re.I  # very short names such as IBM stay case-sensitive
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", flags)


def _sentences_with_spans(text: str) -> list[tuple[int, int]]:
    spans, last = [], 0
    for m in _SENT_SPLIT.finditer(text):
        spans.append((last, m.start()))
        last = m.end()
    spans.append((last, len(text)))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def _list_items(text: str) -> list[tuple[int, int, int]]:
    """(line_start, line_end, ordinal) for each list line; ordinal restarts per contiguous list block."""
    items, pos, ordinal, prev_was_list = [], 0, 0, False
    for line in text.split("\n"):
        end = pos + len(line)
        if _LIST_LINE.match(line):
            ordinal = ordinal + 1 if prev_was_list else 1
            items.append((pos, end, ordinal))
            prev_was_list = True
        elif line.strip():
            prev_was_list = False
        pos = end + 1
    return items


def _intro_has_cue(text: str, item_start: int) -> bool:
    before = text[max(0, item_start - 260):item_start]
    lines = [ln for ln in before.split("\n") if ln.strip() and not _LIST_LINE.match(ln)]
    return bool(lines) and any(p.search(lines[-1]) for p in LIST_INTRO_CUES)


def analyse_text(text: str, subjects: list[Subject]) -> list[MentionResult]:
    text = text or ""
    pats = [compile_subject(s) for s in subjects]
    matches: list[list[re.Match]] = [list(p.finditer(text)) if p else [] for p in pats]
    sents = _sentences_with_spans(text)
    items = _list_items(text)
    results: list[MentionResult] = []
    # sentence-level attribution of cues to the nearest mention
    credit: dict[int, dict[str, int]] = {i: {"pos": 0, "neg": 0, "far": 0} for i in range(len(subjects))}
    pos_cue_at: dict[int, list[str]] = {i: [] for i in range(len(subjects))}
    for a, b in sents:
        sent = text[a:b]
        here = [(i, m.start() + 0, m.end()) for i, ms in enumerate(matches) for m in ms if a <= m.start() < b]
        if not here:
            continue
        neg_spans = [cm.span() for p in _NEG for cm in p.finditer(sent)]
        for kind, plist in (("neg", _NEG), ("pos", _POS)):
            for p in plist:
                for cm in p.finditer(sent):
                    if kind == "pos" and any(cm.start() < nb and cm.end() > na for na, nb in neg_spans):
                        continue  # "not recommended" must not also count as a recommendation
                    cpos = a + cm.start()
                    best = min(here, key=lambda h: min(abs(cpos - h[1]), abs(cpos - h[2])))
                    dist = min(abs(cpos - best[1]), abs(cpos - best[2]))
                    ties = [h for h in here if min(abs(cpos - h[1]), abs(cpos - h[2])) == dist]
                    for h in ties:
                        near = dist <= CUE_WINDOW
                        if kind == "pos":
                            credit[h[0]]["pos" if near else "far"] += 1
                            if near:
                                pos_cue_at[h[0]].append(cm.group(0).lower())
                        elif near:
                            credit[h[0]]["neg"] += 1
    for i, subj in enumerate(subjects):
        ms = matches[i]
        r = MentionResult(subject_name=subj.name, subject_type=subj.kind, competitor_id=subj.competitor_id)
        if not ms:
            r.reason = "No mention found."
            results.append(r)
            continue
        r.mentioned, r.count = True, len(ms)
        r.first_position_pct = round(ms[0].start() / max(1, len(text)) * 100, 1)
        r.evidence = [snippet_around(text, m.start(), m.end()) for m in ms[:3]]
        # list rank: mention near the start of a list line
        in_list, intro_cue = False, False
        for (ls, le, ordinal) in items:
            for m in ms:
                if ls <= m.start() < le:
                    in_list = True
                    if m.start() - ls <= 70 and r.list_rank is None:
                        r.list_rank = ordinal
                        intro_cue = _intro_has_cue(text, ls)
                    break
        c = credit[i]
        cues = sorted(set(pos_cue_at[i]))
        if c["neg"] and not c["pos"]:
            r.mention_type, r.confidence = "discouraged", "medium"
            r.reason = "A warning or negative phrase sits next to the brand in the same sentence."
        elif c["neg"] and c["pos"]:
            r.mention_type, r.confidence = "mentioned", "low"
            r.reason = "Both positive and negative phrases appear near the brand. Review the answer."
        elif c["pos"]:
            r.mention_type, r.confidence = "recommended", "high"
            r.reason = f"Recommendation wording next to the brand ({', '.join(cues[:3])})."
        elif r.list_rank is not None and r.list_rank <= 3 and intro_cue:
            r.mention_type, r.confidence = "recommended", "medium"
            r.reason = f"Ranked number {r.list_rank} in a list introduced as a best, top or recommended list."
        elif in_list:
            r.mention_type, r.confidence = "listed", "medium"
            r.reason = "The brand appears as an item in a list without recommendation wording."
        else:
            r.mention_type, r.confidence = "mentioned", "high" if not c["far"] else "medium"
            r.reason = "The brand is named, with no recommendation wording next to it."
            if c["far"]:
                r.reason += " Recommendation wording appears in the sentence but is attributed to other text."
        results.append(r)
    return results


def classify_citation(url: str, domain: str, website: str, target_domains: list[str], competitors: list[dict]) -> tuple[bool, str]:
    """Return (is_target, competitor_name). Competitors are dicts with name and domain."""
    is_target = False
    for td in [website, *target_domains]:
        if td and (same_site(url, td) if url else False):
            is_target = True
        elif td and domain and registrable_domain(td) == domain:
            is_target = True
    comp = ""
    if not is_target:
        for c in competitors:
            cd = c.get("domain") or ""
            if cd and domain and registrable_domain(cd) == domain:
                comp = c["name"]
                break
    return is_target, comp
