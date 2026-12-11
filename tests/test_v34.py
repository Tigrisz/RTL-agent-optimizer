import unittest

from src.optimization import v34_engine


class TestsV34(unittest.TestCase):
    def test_faster_mapped_design_can_have_more_logic_levels(self):
        baseline = {"area": 100.0, "real_delay_ns": 1.0, "delay": 3}
        candidate = {"area": 105.0, "real_delay_ns": 0.7, "delay": 5,
                     "equivalent": True, "timing_met": None, "evaluate": {"status": "success"}}

        self.assertFalse(v34_engine.logic_depth_limit)
        self.assertTrue(v34_engine.acceptable(candidate, baseline))
        self.assertFalse(v34_engine.acceptable(dict(candidate, timing_met=False), baseline))
        self.assertFalse(v34_engine.acceptable(dict(candidate, equivalent=False), baseline))

    def test_weak_rule_results_send_measured_parent_to_model(self):
        baseline = {"area": 100.0, "real_delay_ns": 1.0}
        row = {"area": 98.0, "real_delay_ns": 1.0, "equivalent": True,
               "timing_met": None, "evaluate": {"status": "success"}, "source": "rule"}
        feedback = {"baseline": baseline}

        self.assertIs(v34_engine.select([row] * 4, baseline, feedback), row)
        self.assertEqual(feedback["route"], "refine-measured")
        self.assertFalse(v34_engine.stop_search([row] * 4, baseline))
        self.assertTrue(v34_engine.stop_search([dict(row, area=95.0)] * 4, baseline))
