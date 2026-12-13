# Visibility metrics and detection rules

These metrics describe how a brand appears in collected AI answers. They are **separate from the Citation Quality Score** (CQS), whose 16 metrics, four pillars and formulas are unchanged. See `config/scoring.py` and the Methodology page for the CQS.

A **valid answer** is one collected without an error. Failed requests are counted separately and excluded from every rate.

| Metric | Formula |
|---|---|
| Brand mention rate | answers that mention the brand / valid answers x 100 |
| Brand recommendation rate | answers where the brand is classified as recommended / valid answers x 100 |
| Brand citation rate | answers with at least one citation to the brand's own domain / valid answers x 100 |
| Brand citation frequency | total citations pointing to the brand's own domain |
| Competitor mention frequency and rate | answers mentioning the competitor, and that count / valid answers x 100 |
| Competitor recommendation frequency and rate | same, for recommended |
| Share of observed brand mentions | brand mention answers / (brand mention answers + all competitor mention answers) x 100. Only tracked brands count |
| Share of observed recommendations | the same with recommendation answers |
| Citation source frequency | citations per domain across the run |
| Unique cited domains | number of distinct domains across all citations in the run |
| Visibility by provider and by prompt | every rate above computed on the answers of that provider or prompt |
| Historical change | stored per run as observations. A change is the newer value minus the older value, in percentage points |

A discouraged mention counts as a mention but not as a recommendation. Manual corrections made on the monitoring page feed straight into these rates.

## How mentions and recommendations are detected (`geo/monitoring/detect.py`)

1. **Matching.** Brand name, aliases and domain, on word boundaries, case insensitive (names of three letters or fewer are case sensitive). Spaces match spaces or hyphens.
2. **Sentence context.** For each sentence containing a brand, recommendation wording (for example best, recommend, top pick, popular choice, ideal, standout) is credited **only to the nearest brand** within 110 characters. "X is the best, while Y is cheaper" credits X only.
3. **Negation.** Phrases such as "not recommended", "would not recommend", "avoid", "falls short" mark the brand as **discouraged**. Recommendation words inside such a phrase are ignored.
4. **Lists.** A brand at the start of a bullet or numbered line is **listed**. Ranked 1 to 3 under an introduction that says best, top, recommended or similar, it is **recommended** with medium confidence.
5. **Output.** Each brand gets a type (absent, mentioned, listed, recommended, discouraged), count, first position, list rank, confidence, a plain-language reason and up to three evidence snippets.

This is a transparent heuristic, not a language model judgement, so edge cases occur: a brand name that is also a common word can be matched wrongly, and sarcasm is not understood. Use the **Correct classification** control on the monitoring page to fix any answer. Corrections are stored and used in all metrics.

## Citations and sources

* **AI citation:** returned by the provider API inside an answer. Stored with origin `ai_provider`.
* **Search discovered:** found by Tavily, Brave or Google Programmable Search for your query. Stored with origin `search_discovered`. Never counted as an AI citation.
* **User provided:** URLs you add. Origin `user_provided`.

Discovered and user provided pages are fetched only when you run New Analysis (or when the API is told to use discovery), through the original collector, which blocks private network addresses and does not bypass access controls. Automated discovery also checks `robots.txt` first.

## Using answers in the original engine

For New Analysis the collected answers become the original engine's "AI answers": the provider answer text and its citations. Gemini grounding links are redirects, so they are passed to the engine as `https://<domain from the source title>`, which is a domain level reference.
