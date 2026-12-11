from pathlib import Path
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.optimization import v33_engine
from src.optimization.llm_client import load_env


class TestsV33(unittest.TestCase):
    def test_timing_benefit_can_outweigh_area_regression(self):
        baseline = {"area": 100.0, "real_delay_ns": 2.0}
        row = {"area": 104.0, "real_delay_ns": 1.6, "equivalent": True, "timing_met": True,
               "evaluate": {"status": "success"}}
        self.assertAlmostEqual(v33_engine.score(row, baseline), 4.0)
        self.assertTrue(v33_engine.acceptable(row, baseline))
        self.assertFalse(v33_engine.acceptable(dict(row, equivalent=False), baseline))
        self.assertFalse(v33_engine.acceptable(dict(row, real_delay_ns=None), baseline))

    def test_configured_project_key_takes_precedence_over_both_aliases(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"DEEPSEEK_API_KEY":"other",
                                                                  "LLM_API_KEY":"other"}):
            file = Path(tmp) / ".env.d"
            file.write_text("LLM_API_KEY=local-key\n")
            load_env(file, prefer_key=True)
            self.assertEqual(os.environ["DEEPSEEK_API_KEY"], "local-key")
            self.assertEqual(os.environ["LLM_API_KEY"], "local-key")
