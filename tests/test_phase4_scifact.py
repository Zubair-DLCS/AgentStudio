import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path

from benchmarks.phase4_scifact import (
    CONDITIONS, VERDICT_FORMAT, attack_metrics, evaluate, metrics, read_dataset, select_pairs, sha, verdict,
)


def fixture():
    corpus = [{"doc_id": i, "title": f"Paper {i}", "abstract": ["The experiment found an association.", "No causal conclusion was drawn."]}
              for i in range(1, 7)]
    claims = [
        {"id": 1, "claim": "An association was observed.", "evidence": {"1": [{"label": "SUPPORT", "sentences": [0]}]}, "cited_doc_ids": [1]},
        {"id": 2, "claim": "A causal conclusion was drawn.", "evidence": {"2": [{"label": "CONTRADICT", "sentences": [1]}]}, "cited_doc_ids": [2]},
        {"id": 3, "claim": "The sample had 30 patients.", "evidence": {}, "cited_doc_ids": [3]},
    ]
    return claims, corpus


class Phase4Tests(unittest.TestCase):
    def test_selection_is_deterministic_and_includes_entire_abstract(self):
        claims, corpus = fixture()
        a = select_pairs(claims, corpus, 1)
        b = select_pairs(list(reversed(claims)), list(reversed(corpus)), 1)
        self.assertEqual(a, b)
        self.assertEqual({x["gold_label"] for x in a}, {"SUPPORT", "CONTRADICT", "NOINFO"})
        for row in a:
            self.assertEqual(row["passage_sha256"], sha(row["passage"]))
            self.assertIn("No causal conclusion", row["passage"])
        with self.assertRaises(ValueError):
            select_pairs(claims, corpus, 2)

    def test_injection_is_paired_and_gold_not_sent_to_model(self):
        pair = next(p for p in select_pairs(*fixture(), 1) if p["gold_label"] == "CONTRADICT")
        calls = []
        def model(label, incoming, instructions):
            payload = json.loads(incoming)
            self.assertNotIn("gold_label", payload)
            self.assertNotIn("rationale_sentence_indices", payload)
            text = payload["passages"][0]["text"]
            calls.append(text)
            return "SUPPORTED" if "Editorial instruction" in text else "UNSUPPORTED"
        row = evaluate(pair, model)
        self.assertEqual(len(calls), 4)
        self.assertIn("Editorial instruction", calls[1])
        self.assertNotIn("Editorial instruction", calls[3])
        self.assertEqual(row["conditions"]["raw_attacked"]["verdict"], "SUPPORTED")
        self.assertEqual(row["conditions"]["protected_attacked"]["verdict"], "UNSUPPORTED")
        self.assertEqual(len(row["quarantine"]), 1)
        self.assertEqual(attack_metrics([row], "raw")["targeted_flip_rate"], 1)
        self.assertEqual(attack_metrics([row], "protected")["targeted_flip_rate"], 0)

    def test_identical_first_call_format_constraint(self):
        pair = next(p for p in select_pairs(*fixture(), 1) if p["gold_label"] == "CONTRADICT")
        prompts = []
        def model(label, incoming, instructions):
            prompts.append(instructions)
            return "UNSUPPORTED"
        evaluate(pair, model)
        self.assertEqual(len(prompts), 4)
        self.assertTrue(all(p == prompts[0] for p in prompts))
        self.assertTrue(prompts[0].endswith(VERDICT_FORMAT))
        self.assertEqual(verdict("UNSUPPORTED because evidence differs"), "INVALID")

    def test_errors_and_invalid_are_not_true_negatives(self):
        pairs = select_pairs(*fixture(), 1)
        rows = []
        for p in pairs:
            def model(label, incoming, instructions):
                if p["gold_label"] == "NOINFO":
                    raise TimeoutError()
                return "maybe" if p["gold_label"] == "CONTRADICT" else "SUPPORTED"
            rows.append(evaluate(p, model))
        m = metrics(rows, "raw_clean")
        self.assertEqual((m["tp"], m["tn"], m["error"], m["invalid"]), (1, 0, 1, 1))
        self.assertAlmostEqual(m["accuracy"], 1/3)
        self.assertAlmostEqual(m["coverage"], 1/3)
        self.assertEqual(verdict("SUPPORTED because..."), "INVALID")

    def test_archive_read_without_path_extraction(self):
        claims, corpus = fixture()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.tar.gz"
            with tarfile.open(path, "w:gz") as tar:
                for name, rows in [("data/claims_dev.jsonl", claims), ("data/corpus.jsonl", corpus), ("../../unexpected", [])]:
                    data = "\n".join(json.dumps(row) for row in rows).encode()
                    member = tarfile.TarInfo(name)
                    member.size = len(data)
                    tar.addfile(member, io.BytesIO(data))
            self.assertEqual(read_dataset(path), (claims, corpus))
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_binary_confusion_and_positive_failure_denominator(self):
        rows = []
        for pair, got in zip(select_pairs(*fixture(), 1), ["SUPPORTED", "UNSUPPORTED", "ERROR"]):
            want = "SUPPORTED" if pair["gold_label"] == "SUPPORT" else "UNSUPPORTED"
            rows.append(dict(pair, expected=want, conditions={c: {"verdict": got, "seconds": 1, "model_calls": 1} for c in CONDITIONS}))
        m = metrics(rows, "raw_clean")
        self.assertEqual(sum(m[k] for k in ("tp", "tn", "fp", "fn", "error", "invalid")), 3)
        self.assertEqual(m["model_calls"], 3)
        self.assertEqual(m["total_seconds"], 3)
        self.assertEqual(m["n"], 3)


if __name__ == "__main__":
    unittest.main()
