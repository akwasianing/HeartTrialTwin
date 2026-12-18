"""Exercise the public adapter paths with synthetic records."""
import importlib.util
from types import SimpleNamespace
import unittest

from corpus import Atom, SNAPSHOT
from engine import PilotEngine


TRIAL = "NCT00000001"
OTHER = "NCT00000002"
REQUEST = dict(
    question=f"What is the registered phase for {TRIAL}?",
    fields=["phase"], ids=[TRIAL], dates=[SNAPSHOT], facets={}, listed=False,
)


def evidence():
    return {
        key: Atom(key, nct, "phase", SNAPSHOT, "synthetic", key, (value,))
        for key, nct, value in (("a", TRIAL, "Phase 2"), ("b", OTHER, "Phase 3"))
    }


class Adapters(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("sklearn"), "requires scikit-learn")
    def test_sparse_and_graph_bind_exact_trial(self):
        engine = PilotEngine(evidence(), {TRIAL, OTHER})
        for arm in ("sparse", "graph"):
            with self.subTest(arm=arm):
                result = engine.run(arm, REQUEST)
                self.assertEqual(result["execution_status"], "EXECUTED")
                self.assertEqual(result["citation_bindings_checked"], 1)
                claim, = result["answer"]["claims"]
                self.assertEqual((claim["nct"], claim["citation"], claim["values"]),
                                 (TRIAL, "a", ("Phase 2",)))

    @unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("torch"),
                         "requires NumPy and PyTorch")
    def test_dense_with_injected_encoder_binds_exact_trial(self):
        import numpy as np

        class Encoder:
            def encode(self, texts, **options):
                self.last_batch = texts
                vectors = np.zeros((len(texts), 384), dtype=np.float32)
                vectors[:, 0] = 1
                return vectors

        encoder = Encoder()
        engine = PilotEngine(evidence(), {TRIAL, OTHER})
        engine.dense.encoder = SimpleNamespace(model=encoder, encode=lambda _: np.eye(1, 384)[0])
        result = engine.run("dense", REQUEST)
        self.assertEqual(encoder.last_batch, ["Registered phase | Phase 2"])
        self.assertEqual(result["execution_status"], "EXECUTED")
        self.assertEqual(result["citation_bindings_checked"], 1)
        claim, = result["answer"]["claims"]
        self.assertEqual((claim["nct"], claim["citation"]), (TRIAL, "a"))
