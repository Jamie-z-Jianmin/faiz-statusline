"""Unit tests for zero-heavy-dep `_core_math.py`."""

import os
import tempfile
import unittest

from faiz_statusline import _core_math as cm


class TestCoreMath(unittest.TestCase):
    def test_parse_iso_epoch_handles_z_offset_and_nanos(self) -> None:
        ep_z = cm.parse_iso_epoch("2026-12-19T12:00:00Z")
        ep_ns = cm.parse_iso_epoch("2026-12-19T12:00:00.123456789Z")
        ep_tz = cm.parse_iso_epoch("2026-12-19T20:00:00+08:00")
        self.assertIsNotNone(ep_z)
        self.assertEqual(ep_z, ep_ns)
        self.assertEqual(ep_z, ep_tz)
        self.assertIsNone(cm.parse_iso_epoch("not-a-date"))

    def test_disp_width_ascii_and_cjk(self) -> None:
        self.assertEqual(cm.disp_width("Context 35%"), 11)
        self.assertEqual(cm.disp_width("上下文 35%"), 10)
        self.assertLessEqual(cm.disp_width(cm.truncate_to_width("上下文长度超限测试", 8)), 8)

    def test_resolve_quota_family(self) -> None:
        self.assertEqual(cm.resolve_quota_family({"id": "Gemini 4 Neon (High)"}), "gemini")
        self.assertEqual(cm.resolve_quota_family({"display_name": "Orchestrator (Claude Opus 5.5)"}), "gemini")
        self.assertEqual(cm.resolve_quota_family({"id": "claude-sonnet-5.5"}), "3p")
        self.assertIsNone(cm.resolve_quota_family({"id": "unknown-model"}))

    def test_compute_quota_pace_silent_when_healthy_and_warns_when_over(self) -> None:
        # Healthy: 50% elapsed (2.5h), only 20% used (80% remaining) -> show_eta False
        healthy = cm.compute_quota_pace(80.0, 9000, cm.WINDOW_5H_SECONDS)
        self.assertIsNotNone(healthy)
        self.assertFalse(healthy["show_eta"])
        # Over-burning: 50% elapsed (2.5h), 82% used (18% remaining) -> show_eta True
        hot = cm.compute_quota_pace(18.0, 9000, cm.WINDOW_5H_SECONDS)
        self.assertIsNotNone(hot)
        self.assertTrue(hot["show_eta"])
        self.assertIsNotNone(hot["runs_out_seconds"])
        self.assertLess(hot["runs_out_seconds"], 9000)

    def test_resolve_effective_context_infers_server_budget(self) -> None:
        # 179,200 / 512,000 = 35.0% exact inside a 1,048,576 window
        info = cm.resolve_effective_context(
            {"total_input_tokens": 179_200, "context_window_size": 1_048_576, "used_percentage": 35.0},
            {"id": "Gemini 4 Neon (High)"},
        )
        self.assertEqual(info["effective_max"], 512_000)
        self.assertEqual(info["source"], "inferred_budget")
        self.assertAlmostEqual(info["pct"], 35.0, places=2)

    def test_fmt_ttl_countdown(self) -> None:
        self.assertEqual(cm.fmt_ttl_countdown(18), "4m42s")
        self.assertEqual(cm.fmt_ttl_countdown(18, tight=True), "4m42")
        self.assertEqual(cm.fmt_ttl_countdown(265), "35s")
        self.assertEqual(cm.fmt_ttl_countdown(400), "0s")
        self.assertEqual(cm.fmt_ttl_countdown(None), "")

    def test_aggregate_gcp_60s(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p1 = os.path.join(td, "sess_a.tsv")
            with open(p1, "w", encoding="utf-8") as fh:
                fh.write("# sz=100\n1\t1000\t25000\n2\t1030\t40000\n3\t900\t999999\n")
            tpm, rpm, cids = cm.aggregate_gcp_60s(td, 1050)
            self.assertEqual((tpm, rpm, cids), (65000, 2, 1))


if __name__ == "__main__":
    unittest.main()
