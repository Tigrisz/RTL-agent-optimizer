from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from src.optimization import v35_engine


class TestsV35(TestCase):
    def test_candidate_text_comes_from_model(self):
        original = "module m(input a, output y); assign y = a; endmodule"
        generated = "module m(input a, output y); assign y = ~~a; endmodule"
        profile = {"top": "m", "cells": {}, "ports": {}, "parameters": {},
                   "tags": [], "modules": ["m"], "netlist_status": "success"}
        client = Mock(return_value=({"strategy": "model choice", "rtl": generated}, {"total_tokens": 82}))

        with TemporaryDirectory() as directory:
            source = Path(directory) / "gold.v"
            source.write_text(original, encoding="utf-8")
            optimizer = v35_engine.Optimizer(directory, client=client)
            with patch.object(optimizer, "profile", return_value=profile), patch(
                "src.optimization.v2_engine.rules_generate", side_effect=AssertionError("unexpected RTL rule")
            ):
                result = optimizer.optimize(source, {"top": "m"})
            self.assertEqual(result["status"], "success")
            self.assertEqual(result["source"], "llm")
            self.assertEqual(Path(result["candidate_path"]).read_text(encoding="utf-8").strip(), generated)
            self.assertEqual(result["usage"]["total_tokens"], 82)
            client.assert_called_once()

    def test_selection_requires_model_provenance_and_equivalence(self):
        base = {"area": 100, "real_delay_ns": 1.0}
        row = {"area": 91, "real_delay_ns": 0.8, "timing_met": None, "equivalent": True,
               "source": "llm", "evaluate": {"status": "success"}}
        self.assertTrue(v35_engine.acceptable(row, base))
        self.assertFalse(v35_engine.acceptable(dict(row, source="rule"), base))
        self.assertFalse(v35_engine.acceptable(dict(row, equivalent=False), base))
