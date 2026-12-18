# December retrieval pilot methodology

## Corpus and research scope

The current-data slice uses the pinned September 5, 2026 AACT snapshot and the
existing 2,824-trial research cohort. The historical slice contains 72 archived
registry observations across 24 trials. Each record carries its original date,
trial identity and source binding. The historical slice uses recorded registry
status on exact requested observation dates. Archive timestamps identify
observations. The archive design cannot establish event dates.

Submitted and browse conditions retain their source designations. Interventions
retain their types, sponsors preserve the original lead role, and planned
outcomes retain the registered measure, type and time frame. Registered planned
outcomes are distinct from observed effects.

## Shared request and retrieval

Each arm receives question text, fields, an exact NCT scope when stated, dates,
entity predicates and enumeration intent. This evaluates controlled requests.
A separate study would be needed to evaluate unrestricted natural-language
routing. Each arm uses stable ranking and one source-bound deterministic
renderer.

| Method | Retrieval |
| --- | --- |
| Structured | Parameterized in-memory SQLite lookup and same-trial, same-date exact entity joins |
| Sparse | Normalized TF-IDF cosine with word unigrams and bigrams |
| Dense | CPU MiniLM cosine over the bounded eligible evidence pool |
| Graph | Sparse prefix expanded through original typed relationships on the same trial and date |

Term matching uses casefolding and whitespace normalization. The graph begins
with eight sparse seeds, examines at most 64 typed atoms and adds at most 24
distinct atoms. Historical rows provide no inferred graph edges. The ranking
depth is 128. Packing allows up to eight trials, 32 evidence atoms and 16,000
serialized characters. Evidence atoms remain intact. The renderer cites the
specific trial, date and evidence records and discloses incomplete scope.
The shared text gate supports a narrow grammar and can request clarification
or abstain on unsupported premises.

## Evaluation and interpretation

Synthetic tests validate ranking and source-binding contracts. The saved
48-question run used provisional AI-assisted references. A pairing of bounded
graph expansion and sparse retrieval is the prespecified scientific contrast
after independent review. A structured same-trial join can recover equivalent
evidence. Independent reference adjudication, shared eligibility, paired
uncertainty accounting for overlapping trials or families, and a separate
unexposed confirmation set are needed for stronger conclusions.
[Metric definitions](METRIC_SPECIFICATION.md)
