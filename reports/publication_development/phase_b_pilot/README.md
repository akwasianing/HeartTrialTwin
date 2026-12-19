# HeartTrialTwin retrieval benchmark

The HeartTrialTwin retrieval study asks whether bounded graph expansion changes
evidence retrieval for questions that require multiple records. The pilot uses
48 predefined questions and a shared structured request format. A saved
exploratory run recorded 192 executions across four methods. That count describes
execution coverage. Reference labels are provisional and AI-assisted.
Independent human adjudication and confirmation on a new set remain pending.

- [Methods](PILOT_PROTOCOL.md) specifies the corpus, retrieval arms, shared
  evidence policy and proposed paired comparison.
- [Metrics](METRIC_SPECIFICATION.md) defines precision, recall, support sets,
  abstention, source binding, denominators and the independent-scoring gate.
- [Reproduction](REPRODUCIBILITY.md) shows how to run the available tests and
  identifies the prerequisites for replay.

Benchmark questions, proposed answers, reviewer materials and case-level runs
are under embargo during independent review. This release exposes the retrieval
and evaluation code using synthetic cases. Numeric benchmark scores and
method-specific conclusions are deferred to protect adjudication.
