"""Rule-based findings and recommendations. Every statement is derived from the stored data."""
from __future__ import annotations

from typing import Optional


def _f(v: Optional[float]) -> str:
    return "n/a" if v is None else f"{v:.0f}%"


def build_findings(metrics: dict, by_provider: dict[str, dict], by_prompt: dict[str, dict], brand: str,
                   previous: Optional[dict] = None) -> tuple[list[str], list[str]]:
    findings: list[str] = []
    actions: list[str] = []
    n = metrics.get("answers_valid", 0)
    if n == 0:
        return ["No valid AI answers have been collected yet."], ["Run a collection after configuring at least one provider."]
    mr, rr, cr = metrics["mention_rate"], metrics["recommendation_rate"], metrics["citation_rate"]
    findings.append(f"{brand} was mentioned in {_f(mr)} of {n} valid answers, recommended in {_f(rr)} and cited with its own domain in {_f(cr)}.")
    if mr is not None and mr < 30:
        actions.append("Visibility is low. Strengthen entity clarity on the website (About, product and comparison pages) and earn mentions on the third-party sources AI answers already cite.")
    if mr and rr is not None and rr < mr * 0.5:
        findings.append(f"{brand} is named far more often than it is recommended ({_f(mr)} mentioned, {_f(rr)} recommended).")
        actions.append("Turn mentions into recommendations with clear, evidence-backed positioning: who the product is best for, proof points, reviews and comparison content.")
    comps = metrics.get("competitors", {})
    if comps:
        lead = max(comps.items(), key=lambda kv: (kv[1]["mention_rate"] or 0))
        if (lead[1]["mention_rate"] or 0) > (mr or 0):
            findings.append(f"{lead[0]} is mentioned more often than {brand} ({_f(lead[1]['mention_rate'])} versus {_f(mr)}).")
            actions.append(f"Study the answers where {lead[0]} appears and {brand} does not, and close the content or source gaps that explain the difference.")
        elif comps:
            findings.append(f"{brand} leads the tracked competitors on mention rate.")
    if metrics.get("share_of_mentions") is not None:
        findings.append(f"Share of observed brand mentions is {_f(metrics['share_of_mentions'])} among the brands you track.")
    if len(by_provider) > 1:
        ranked = sorted(((p, m["mention_rate"]) for p, m in by_provider.items() if m["answers_valid"]), key=lambda x: x[1] or 0, reverse=True)
        if ranked and ranked[0][1] != ranked[-1][1]:
            findings.append(f"Visibility differs by provider: highest on {ranked[0][0]} ({_f(ranked[0][1])}), lowest on {ranked[-1][0]} ({_f(ranked[-1][1])}).")
            actions.append(f"Review why {ranked[-1][0]} answers omit {brand}. Provider results differ because each uses its own retrieval and ranking.")
    zero = [p for p, m in by_prompt.items() if m["answers_valid"] and not m["mention_count"]]
    if zero:
        sample = "; ".join(f'"{z[:70]}"' for z in zero[:3])
        findings.append(f"{brand} was never mentioned for {len(zero)} of {len(by_prompt)} prompts, for example {sample}.")
        actions.append("Create or improve pages that answer the prompts where the brand is absent, then re-run the collection to measure the change.")
    if metrics.get("citation_frequency", 0) == 0 and metrics.get("total_citations", 0) > 0:
        findings.append(f"Providers returned {metrics['total_citations']} citations but none pointed to {brand}'s own domain.")
        actions.append("Make key pages easier to cite: direct answers near the top, descriptive headings, clear facts and schema markup. Use the New Analysis page to score a specific page.")
    top = [d for d, c in metrics.get("top_domains", [])[:5]]
    if top:
        findings.append("Most cited domains: " + ", ".join(top) + ".")
        actions.append("Check whether these frequently cited domains cover your brand. Reviews, directories and editorial pages that AI answers cite are the highest value places to be accurately represented.")
    if previous:
        for key, label in (("mention_rate", "Mention rate"), ("recommendation_rate", "Recommendation rate"), ("citation_rate", "Citation rate")):
            cur, prev = metrics.get(key), previous.get(key)
            if cur is not None and prev is not None and abs(cur - prev) >= 5:
                findings.append(f"{label} {'rose' if cur > prev else 'fell'} by {abs(cur - prev):.0f} points since the previous run ({_f(prev)} to {_f(cur)}).")
    if metrics.get("answers_failed"):
        findings.append(f"{metrics['answers_failed']} answer requests failed and are excluded from the rates.")
    return findings, actions
