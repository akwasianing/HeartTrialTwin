# Phase B metric specification

The executable definitions are in [metrics.py](metrics.py). Synthetic fixtures use hand-computed denominators. Scientific answer scoring requires the state `INDEPENDENTLY_ADJUDICATED_LOCKED`. Setting that string is an API precondition, not evidence of human review. No scientific score is computed on the Phase B requests.

## Retrieval

Use canonical source IDs and first-occurrence deduplication before cutting at K. The planned K values are 1, 5, 10 and 32. Score and store raw and delivered ranking metrics separately. Unbounded source coverage statements require exhaustive evidence review.

| Metric | Numerator and denominator |
|---|---|
| Recall@K | Count independently required propositions for which at least one authorized sufficient source set is fully included through K. Divide by required propositions. A multi-record proof is an AND set. Equivalent sufficient sets are OR alternatives. |
| Precision@K | Relevant unique atoms through K divided by unique returned atoms through K. Independent relevance includes context only where the rubric explicitly accepts it. Ground-truth relevance unavailable returns null for the metric. Use exhaustive gold or state the pooling limits. |
| Required-field coverage | Gold trial/date/field slots whose every required proposition is supported through K divided by gold trial/date/field slots. Metric input proposition IDs use `slot|proposition`, where the slot prefix includes trial, date and field. |
| NCT binding | Set precision and recall on unique NCT IDs through K against the independently expected set, plus exact set equality. Empty/empty gives exact set true, undefined precision and recall. Score true absent/clarification under their own strata. |
| Complete evidence | Every required proposition has one sufficient support set. Undefined when there are no required propositions. |

A non-empty gold set and no evidence produces zero recall and false complete evidence. Precision at empty delivery is undefined. Report answerability and empty counts alongside means. The primary complete-supported analysis must include answerable failures, timeouts and incorrect or missing answers as failures to meet the primary endpoint. A blocked system-level prerequisite must remain visible and can prevent a paired comparison. It does not constitute a measured zero-quality outcome for an unexecuted arm.

## Answers and claim judgments

One independent judgment per published factual claim. Mark `supported`, `contradicted`, `unsupported` or `unjudgeable`. Explicitly record citation correctness for the required NCT, field/value, role and version, and whether a claimed outcome confuses registered versus observed evidence. Match complete required propositions only through supported claims with correct citations. A valid auxiliary fact does not substitute for a required claim.

- **Claims supported by cited evidence:** supported claims with correct citation divided by all claims. **Unsupported-claim rate:** unsupported claims divided by all claims, with contradiction and unjudgeable counts reported separately. A no-claim abstention never receives 100% support.
- **Citation correctness:** claims with correct source bindings divided by claims issuing a citation. Phase B's renderer permits one source citation per published claim. **Citation coverage:** validly cited claims divided by all claims.
- **Contradictions and planned/observed confusion:** raw counts, with denominator of total claims available for description. Applicability for planned/observed errors should additionally be reported on outcome questions.
- **Complete supported answer:** for an adjudicated answerable question, every required proposition is supported and cited, all published factual claims are supported and cited, and no planned/observed confusion or partial/abstain status. Optional correct details are allowed.
- **Abstention:** report appropriate clarification on an ambiguous question, appropriate refusal on unsupported or absent-NCT questions, and inappropriate refusal/clarification on answerable ones. A mixed case must disclose the missing part and be judged for its supported portion separately. The automated partial-disclosure flag checks status/notice presence, with semantic correctness reserved for independent judgment.

## Operations and uncertainty

Track retrieval and packing seconds, answer construction seconds, delivered evidence count, raw rank depth/candidate IDs, expansion count and typed edges inspected. Report per-arm execution states. The operational scorer uses median and nearest-rank p95 over executed records, with counts and null for an empty population. Raw one-pass engineering timings include cold setup and are unsuitable as efficiency rankings. Track separate cold and warm conditions in a later pilot run. No token costs apply to deterministic output. Model encoding cost remains a retrieval cost. For paired comparison after review use paired question-level differences with uncertainty grouped by overlapping anchors/families and report results per stratum. Preserve the original Phase A analysis and confirmation gates.
