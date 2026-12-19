# Retrieval benchmark reproducibility

From the repository root, use Python 3.12 or later.

```bash
cd reports/publication_development/phase_b_pilot
python -B -m unittest discover -s tests -v
```

Synthetic policy, structured retrieval, source-binding and evaluation tests work
with the standard library. The sparse and graph smoke test uses scikit-learn.
The dense smoke test uses NumPy, PyTorch and an injected synthetic encoder.
Optional tests skip when those dependencies are absent. The original run used
Python 3.12.14, scikit-learn 1.9.1, sentence-transformers 5.1.2 and PyTorch
2.2.2. Tests need no model downloads, network services or credentials.

Full replay requires separately authorized checksum-pinned graph CSVs and source
cache, archive rows and verified projection, protocol receipts, the frozen
question/request bundle and the exact CPU MiniLM configuration and model cache.
The MiniLM model was `sentence-transformers/all-MiniLM-L6-v2` at revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. The pinned graph manifest SHA-256
is `3ef82624d131b36abc1eb9ad4e89b3439fed9f9600b92262c21bbcbfe6cf8757`.
The loader checks file hashes and verifies the historical projection against the
private replay receipt. A source checkout supports the synthetic suite.
Full replay remains subject to data access and review.

The published implementation makes the original engine normalizer available
without the pilot question generator and exposes pure exploratory scoring
functions for caller-supplied records. The original execution scripts and
records remain preserved in the research archive. Automated citation binding
tests evaluate software behavior. Independent adjudication is needed for
answer-quality claims.
