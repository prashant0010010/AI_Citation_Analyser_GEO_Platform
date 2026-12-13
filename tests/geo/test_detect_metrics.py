from geo.monitoring import detect, insights, metrics as mx

T = detect.Subject("Lumen Ledger", "target", aliases=["LumenLedger"], domain="lumenledger.example")
C = detect.Subject("Ledgerly", "competitor", domain="ledgerly.example", competitor_id=1)


def res(text, *subs):
    return {r.subject_name: r for r in detect.analyse_text(text, list(subs or [T, C]))}


def test_absent_and_plain_mention():
    assert res("Try Xero or MYOB.")["Lumen Ledger"].mention_type == "absent"
    r = res("Lumen Ledger was founded in 2019 in Auckland.")["Lumen Ledger"]
    assert r.mentioned and r.mention_type == "mentioned"


def test_keyword_far_from_brand_is_not_a_recommendation():
    text = "The best tools vary by team size and budget, and many owners compare several options over months. Separately, Lumen Ledger exists."
    assert res(text)["Lumen Ledger"].mention_type == "mentioned"


def test_recommendation_credited_only_to_nearest_brand():
    r = res("Ledgerly is the best choice for freelancers, while Lumen Ledger is cheaper.")
    assert r["Ledgerly"].mention_type == "recommended" and r["Lumen Ledger"].mention_type == "mentioned"


def test_negation_is_discouraged_not_recommended():
    r = res("We would not recommend Lumen Ledger for payroll.")["Lumen Ledger"]
    assert r.mention_type == "discouraged"
    assert res("Avoid Ledgerly if you need inventory.")["Ledgerly"].mention_type == "discouraged"


def test_list_ranking_with_recommendation_intro():
    text = "The best accounting tools:\n1. Lumen Ledger - simple invoicing.\n2. Ledgerly - for freelancers.\n3. Other.\n"
    r = res(text)
    assert r["Lumen Ledger"].list_rank == 1 and r["Lumen Ledger"].mention_type == "recommended" and r["Lumen Ledger"].confidence == "medium"
    text2 = "Some tools you could look at:\n- Lumen Ledger\n- Ledgerly\n"
    assert res(text2)["Lumen Ledger"].mention_type == "listed"


def test_alias_domain_and_hyphen_variants_and_boundaries():
    assert res("See lumenledger.example for details.")["Lumen Ledger"].mentioned
    assert res("LumenLedger is popular choice among startups.")["Lumen Ledger"].mention_type == "recommended"
    assert res("Lumen-Ledger works.")["Lumen Ledger"].mentioned
    assert not res("Lumen Ledgers are not a thing.")["Lumen Ledger"].mentioned


def test_short_names_are_case_sensitive():
    ibm = detect.Subject("IBM", "competitor")
    assert not res("the ibm of old", ibm)["IBM"].mentioned and res("IBM leads.", ibm)["IBM"].mentioned


def test_evidence_and_position_recorded():
    r = res("Intro text. Lumen Ledger is the best option for teams.")["Lumen Ledger"]
    assert r.evidence and "Lumen Ledger" in r.evidence[0] and r.first_position_pct is not None and r.reason


def test_citation_classification():
    comps = [{"name": "Ledgerly", "domain": "ledgerly.example"}]
    assert detect.classify_citation("https://www.lumenledger.example/a", "lumenledger.example", "https://lumenledger.example", [], comps) == (True, "")
    assert detect.classify_citation("https://ledgerly.example/x", "ledgerly.example", "https://lumenledger.example", [], comps) == (False, "Ledgerly")
    assert detect.classify_citation("https://other.example", "other.example", "https://lumenledger.example", [], comps) == (False, "")


def _ans(prov, prompt, target, comp=None, cites=()):
    ms = [{"subject_type": "target", "subject_name": "T", "mention_type": target}]
    if comp is not None:
        ms.append({"subject_type": "competitor", "subject_name": "C", "mention_type": comp})
    return {"status": "ok", "provider": prov, "prompt_text": prompt, "mentions": ms, "citations": list(cites)}


def test_metric_formulas():
    own = {"domain": "t.example", "is_target": True}
    other = {"domain": "o.example", "is_target": False}
    answers = [_ans("a", "p1", "recommended", "mentioned", [own, other]), _ans("a", "p2", "mentioned", "absent", [other]),
               _ans("b", "p1", "absent", "recommended", []), _ans("b", "p2", "absent", "absent", []), {"status": "error", "provider": "b", "prompt_text": "p2", "mentions": [], "citations": []}]
    m = mx.compute(answers, ["C"])
    assert (m["answers_valid"], m["answers_failed"]) == (4, 1)
    assert m["mention_rate"] == 50.0 and m["recommendation_rate"] == 25.0 and m["citation_rate"] == 25.0 and m["citation_frequency"] == 1
    assert m["share_of_mentions"] == round(100 * 2 / (2 + 2), 1) and m["unique_cited_domains"] == 2
    assert m["competitors"]["C"]["mention_rate"] == 50.0 and m["competitors"]["C"]["recommendation_rate"] == 25.0
    assert mx.compute_by(answers, "provider", ["C"])["a"]["mention_rate"] == 100.0
    assert mx.compute_by(answers, "prompt_text", ["C"])["p2"]["mention_rate"] == 50.0


def test_user_override_changes_metrics_and_empty_data_is_safe():
    a = _ans("a", "p", "mentioned")
    a["mentions"][0]["user_override"] = "recommended"
    assert mx.compute([a])["recommendation_rate"] == 100.0
    e = mx.compute([])
    assert e["mention_rate"] is None and e["answers_valid"] == 0
    assert mx.delta(None, 3) is None and mx.delta(10, 4) == 6


def test_observations_cover_all_scopes():
    rows = mx.build_observations([_ans("a", "p1", "mentioned", "mentioned")], ["C"])
    scopes = {(r["scope"], r["metric"]) for r in rows}
    assert ("project", "mention_rate") in scopes and ("provider", "mention_rate") in scopes and ("prompt", "citation_rate") in scopes and ("competitor", "mention_rate") in scopes


def test_findings_are_data_driven():
    m = mx.compute([_ans("a", "p1", "absent", "recommended")], ["C"])
    f, a = insights.build_findings(m, mx.compute_by([_ans("a", "p1", "absent", "recommended")], "provider", ["C"]),
                                   mx.compute_by([_ans("a", "p1", "absent", "recommended")], "prompt_text", ["C"]), "T")
    assert any("never mentioned" in x for x in f) and any("C is mentioned more often" in x for x in f) and a
    assert insights.build_findings(mx.compute([]), {}, {}, "T")[0] == ["No valid AI answers have been collected yet."]
