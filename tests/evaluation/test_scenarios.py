from __future__ import annotations

import os
import unittest

from tests.evaluation import benchmark_scenarios, edge_scenarios, inventory_scenarios, score_scenarios


class EvaluationScenarioTests(unittest.TestCase):
    def test_score_validates_rankings_and_reports_independent_metrics(self) -> None:
        score_scenarios.run()

    @unittest.skipUnless(os.name == "nt", "Windows file locking scenario")
    def test_inventory_preserves_sizes_and_reports_locked_files(self) -> None:
        inventory_scenarios.run()

    @unittest.skipUnless(os.name == "nt", "Windows junction scenario")
    def test_inventory_skips_junctions_and_detects_source_changes(self) -> None:
        edge_scenarios.run()

    @unittest.skipUnless(os.name == "nt", "Windows process memory measurement")
    def test_benchmark_preserves_wal_and_uses_first_submission(self) -> None:
        benchmark_scenarios.run()
