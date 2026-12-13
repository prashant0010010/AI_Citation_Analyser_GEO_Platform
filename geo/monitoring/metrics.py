"""Visibility metrics computed from collected AI answers.

These are separate from the original Citation Quality Score and never change it.
All formulas are documented in docs/METRICS.md and shown in the application.

Definitions (a "valid answer" is one that was collected without error):
  mention rate          = valid answers that mention the brand / valid answers
  recommendation rate   = valid answers where the brand is classified as recommended / valid answers
  citation rate         = valid answers with at least one citation to the brand's own domain / valid answers
  citation frequency    = total citations to the brand's own domain
  share of mentions     = brand mention answers / (brand + all tracked competitors' mention answers)
  unique cited domains  = number of distinct domains across all citations the providers returned
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Iterable, Optional

from geo.util import pct

FORMULAS = {
    "mention_rate": ("Brand mention rate", "Answers that mention the brand / valid answers x 100. A mention is any detected use of the brand name, an alias or its domain."),
    "recommendation_rate": ("Brand recommendation rate", "Answers where the brand is classified as recommended / valid answers x 100. Context-aware, see the detection rules."),
    "citation_rate": ("Brand citation rate", "Answers with at least one citation to the brand's own domain / valid answers x 100. Only citations the provider returned count."),
    "citation_frequency": ("Brand citation frequency", "Total number of citations that point to the brand's own domain across valid answers."),
    "share_of_mentions": ("Share of observed brand mentions", "Brand mention answers / (brand mention answers + all competitor mention answers) x 100. Based only on the brands you track."),
    "share_of_recommendations": ("Share of observed recommendations", "Brand recommendation answers / (brand + competitor recommendation answers) x 100."),
    "unique_cited_domains": ("Unique cited domains", "Number of distinct domains across every citation returned by providers in the run."),
    "competitor_mention_rate": ("Competitor mention rate", "Answers that mention the competitor / valid answers x 100."),
    "competitor_recommendation_rate": ("Competitor recommendation rate", "Answers where the competitor is classified as recommended / valid answers x 100."),
}
HEADLINE = ["mention_rate", "recommendation_rate", "citation_rate", "share_of_mentions", "unique_cited_domains"]


def _type(m: dict) -> str:
    return m.get("user_override") or m.get("mention_type") or "absent"


def _mentioned(m: Optional[dict]) -> bool:
    return bool(m) and _type(m) != "absent"


def _recommended(m: Optional[dict]) -> bool:
    return bool(m) and _type(m) == "recommended"


def compute(answers: list[dict], competitor_names: Iterable[str] = ()) -> dict[str, Any]:
    """answers: dicts with status, mentions (list of dicts) and citations (list of dicts)."""
    comp_names = list(competitor_names)
    valid = [a for a in answers if a.get("status", "ok") == "ok"]
    n = len(valid)
    target_m, comp_m = 0, Counter()
    target_r, comp_r = 0, Counter()
    cited_answers, cite_freq = 0, 0
    dom_counter: Counter = Counter()
    comp_cited: Counter = Counter()
    total_cites = 0
    for a in valid:
        ms = a.get("mentions", [])
        t = next((m for m in ms if m["subject_type"] == "target"), None)
        target_m += _mentioned(t)
        target_r += _recommended(t)
        for m in ms:
            if m["subject_type"] == "competitor":
                comp_m[m["subject_name"]] += _mentioned(m)
                comp_r[m["subject_name"]] += _recommended(m)
        cites = a.get("citations", [])
        total_cites += len(cites)
        own = [c for c in cites if c.get("is_target")]
        cited_answers += 1 if own else 0
        cite_freq += len(own)
        for c in cites:
            if c.get("domain"):
                dom_counter[c["domain"]] += 1
            if c.get("is_competitor") and c.get("competitor_name"):
                comp_cited[c["competitor_name"]] += 1
    all_m = target_m + sum(comp_m.values())
    all_r = target_r + sum(comp_r.values())
    return {
        "answers_total": len(answers), "answers_valid": n, "answers_failed": len(answers) - n,
        "mention_rate": pct(target_m, n), "mention_count": target_m,
        "recommendation_rate": pct(target_r, n), "recommendation_count": target_r,
        "citation_rate": pct(cited_answers, n), "citation_frequency": cite_freq,
        "share_of_mentions": pct(target_m, all_m), "share_of_recommendations": pct(target_r, all_r),
        "unique_cited_domains": len(dom_counter), "total_citations": total_cites,
        "avg_citations_per_answer": round(total_cites / n, 2) if n else None,
        "competitors": {c: {"mention_count": comp_m.get(c, 0), "mention_rate": pct(comp_m.get(c, 0), n),
                            "recommendation_count": comp_r.get(c, 0), "recommendation_rate": pct(comp_r.get(c, 0), n),
                            "citation_frequency": comp_cited.get(c, 0)} for c in comp_names},
        "top_domains": dom_counter.most_common(25),
    }


def compute_by(answers: list[dict], key: str, competitor_names: Iterable[str] = ()) -> dict[str, dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for a in answers:
        groups[str(a.get(key) or "")].append(a)
    return {k: compute(v, competitor_names) for k, v in groups.items()}


def build_observations(answers: list[dict], competitor_names: Iterable[str] = ()) -> list[dict]:
    """Flatten metrics into observation rows: scope, scope_key, metric, value, numerator, denominator."""
    rows: list[dict] = []

    def add(scope, key, metric, value, num=None, den=None):
        rows.append({"scope": scope, "scope_key": str(key)[:190], "metric": metric, "value": value, "numerator": num, "denominator": den})

    def block(scope, key, m):
        n = m["answers_valid"]
        add(scope, key, "mention_rate", m["mention_rate"], m["mention_count"], n)
        add(scope, key, "recommendation_rate", m["recommendation_rate"], m["recommendation_count"], n)
        add(scope, key, "citation_rate", m["citation_rate"], None, n)
        add(scope, key, "citation_frequency", float(m["citation_frequency"]))
        add(scope, key, "share_of_mentions", m["share_of_mentions"])
        add(scope, key, "unique_cited_domains", float(m["unique_cited_domains"]))
        add(scope, key, "answers_valid", float(n))

    overall = compute(answers, competitor_names)
    block("project", "", overall)
    for c, v in overall["competitors"].items():
        add("competitor", c, "mention_rate", v["mention_rate"], v["mention_count"], overall["answers_valid"])
        add("competitor", c, "recommendation_rate", v["recommendation_rate"], v["recommendation_count"], overall["answers_valid"])
    for prov, m in compute_by(answers, "provider", competitor_names).items():
        block("provider", prov, m)
    for ptxt, m in compute_by(answers, "prompt_text", competitor_names).items():
        block("prompt", ptxt, m)
    return rows


def delta(current: Optional[float], previous: Optional[float]) -> Optional[float]:
    if current is None or previous is None:
        return None
    return round(current - previous, 1)
