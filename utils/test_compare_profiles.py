import csv
import json
from pathlib import Path
import tempfile
import unittest

from compare_profiles import read_capture, summary, differences


class ComparisonTests(unittest.TestCase):
    def test_percentiles_and_empty(self):
        self.assertEqual(summary([120, 1, 10, 2]), {"samples": 4, "median": 6, "p95": 120, "p99": 120})
        self.assertEqual(summary([])["samples"], 0)

    def test_ranges_missing_samples_and_stage_shares(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capture.csv"
            path.write_text("frame,domain,stage,ms\n1,cpu,total,10\n2,cpu,total,20\n2,gpu,world,12\n2,gpu,total,15\n3,cpu,total,30\n")
            result = read_capture(path, start=2, end=3)
            self.assertEqual(result["missing_gpu_frames"], [3])
            self.assertEqual(result["stages"]["gpu.world"]["stage_share_pct"], 80)
            self.assertEqual(result["stages"]["cpu.total"]["median"], 25)
            self.assertTrue(result["warnings"])

    def test_phase_and_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capture.csv"
            path.write_text("frame,domain,stage,ms\n1,cpu,total,100\n2,cpu,total,5\n2,gpu,total,4\n")
            columns = ["frame", "phase", "geometry_revision", "light_revision", "x", "y", "z", "yaw", "pitch", "width", "height"]
            with Path(str(path) + ".frames.csv").open("w") as stream:
                writer = csv.writer(stream)
                writer.writerow(columns)
                for frame, phase in [(1, "warmup"), (2, "measured")]:
                    writer.writerow([frame, phase, 1, 1, 0, 1, 2, 3, 0, 64, 64])
            Path(str(path) + ".meta.json").write_text(json.dumps({"configuration": {"lighting": "direct"}, "result": {"complete": True}}))
            result = read_capture(path)
            self.assertEqual(result["selected_frames"], 1)
            self.assertEqual(result["stages"]["cpu.total"]["median"], 5)
            self.assertEqual(result["missing_gpu_frames"], [])
            self.assertEqual(differences(result, result), {})

    def test_empty_context_does_not_promote_startup_to_measurement(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capture.csv"
            path.write_text("frame,domain,stage,ms\n1,cpu,total,100\n")
            Path(str(path) + ".frames.csv").write_text("frame,phase\n")
            result = read_capture(path)
            self.assertEqual(result["selected_frames"], 0)
            self.assertEqual(result["cpu_samples"], 0)

    def test_stale_diagnostics_sidecar_ignored_for_uninstrumented_capture(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capture.csv"
            path.write_text("frame,domain,stage,ms\n1,cpu,total,2\n1,gpu,total,1\n")
            Path(str(path) + ".meta.json").write_text(json.dumps({"configuration": {"benchmark": {"diagnostic_stride": 0}}, "result": {"complete": True}}))
            Path(str(path) + ".diagnostics.csv").write_text("stale incomplete data")
            result = read_capture(path)
            self.assertEqual(result["diagnostics"], {})
            self.assertIsNone(result["missing_diagnostic_frames"])

    def test_missing_enabled_diagnostic_sidecar_reports_all_missing_frames(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capture.csv"
            path.write_text("frame,domain,stage,ms\n1,cpu,total,2\n1,gpu,total,1\n")
            Path(str(path) + ".meta.json").write_text(json.dumps({"configuration": {"benchmark": {"diagnostic_stride": 64}}}))
            result = read_capture(path, phase="all")
            self.assertEqual(result["missing_diagnostic_frames"], [1])
            self.assertTrue(any("no diagnostic sidecar" in w for w in result["warnings"]))

    def test_invalid_samples_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capture.csv"
            for samples in ["1,gpu,total,nan\n", "1,gpu,total,2\n1,gpu,total,3\n"]:
                path.write_text("frame,domain,stage,ms\n" + samples)
                with self.assertRaises(ValueError):
                    read_capture(path)

    def diagnostic_fixture(self, root):
        path = Path(root) / "capture.csv"
        path.write_text("frame,domain,stage,ms\n" + "".join(
            f"{f},cpu,total,10\n{f},gpu,total,{f}\n" for f in range(1, 6)))
        columns = "frame,phase,geometry_revision,light_revision,cache_frame,cache_valid_from,x,y,z,yaw,pitch,width,height\n"
        Path(str(path) + ".frames.csv").write_text(columns +
            "1,warmup,7,1,1,1,0,0,0,0,0,64,64\n"
            "2,measured,7,1,2,1,0,0,0,0,0,64,64\n"
            "3,measured,8,1,3,3,1,0,0,0,0,64,64\n"
            "4,measured,8,2,4,4,1,0,0,0,0,64,64\n"
            "5,measured,8,2,5,4,1,0,0,0,0,64,64\n")
        diagnostic = Path(str(path) + ".diagnostics.csv")
        with diagnostic.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["frame", "geometry_revision", "light_revision", "cache_frame",
                             "cache_valid_from", "stride", "counter", "count"])
            # Out-of-order completion is legitimate. Frame 5 was dropped.
            for f, geometry, light, valid, hits in [(3, 8, 1, 3, 0), (1, 7, 1, 1, 0),
                                                    (4, 8, 2, 4, 0), (2, 7, 1, 1, 9)]:
                for name, count in [("cache_lookups", 10), ("cache_hits", hits),
                                    ("lighting_evaluations", 10 - hits), ("primary_rays", 5),
                                    ("primary_steps", 20), ("sky_rays", 0), ("sky_steps", 0)]:
                    writer.writerow([f, geometry, light, f, valid, 64, name, count])
        return path, diagnostic

    def test_diagnostics_correlate_resets_motion_and_filtered_predecessor(self):
        with tempfile.TemporaryDirectory() as root:
            path, _ = self.diagnostic_fixture(root)
            result = read_capture(path, start=2)
            analysis = result["diagnostic_analysis"]
            self.assertEqual(result["missing_diagnostic_frames"], [5])
            reused = analysis["groups"]["measured/reused/stationary"]
            self.assertEqual(reused["ratios"]["cache_hit_pct"], 90)
            self.assertEqual(reused["ratios"]["primary_steps_per_ray"], 4)
            self.assertIsNone(reused["ratios"]["sky_steps_per_ray"])
            self.assertEqual(reused["gpu_total_ms"]["median"], 2)
            self.assertEqual([event["frame"] for event in analysis["events"]], [3, 4])
            self.assertIn("geometry_revision_changed", analysis["events"][0]["reasons"])
            self.assertIn("light_revision_changed", analysis["events"][1]["reasons"])
            self.assertEqual(analysis["groups"]["measured/invalidated/moving"]["samples"], 1)
            self.assertEqual(analysis["incomplete_frames"], {})

    def test_diagnostics_reject_duplicate_negative_and_mismatched_context(self):
        with tempfile.TemporaryDirectory() as root:
            path, diagnostic = self.diagnostic_fixture(root)
            original = diagnostic.read_text()
            for changed in [original + "2,7,1,2,1,64,cache_hits,1\n",
                            original.replace("cache_hits,9", "cache_hits,-1"),
                            original.replace("2,7,1,2,1,64", "2,9,1,2,1,64")]:
                diagnostic.write_text(changed)
                with self.assertRaises(ValueError):
                    read_capture(path)

    def test_incomplete_diagnostics_and_missing_predecessor_are_explicit(self):
        with tempfile.TemporaryDirectory() as root:
            path, diagnostic = self.diagnostic_fixture(root)
            diagnostic.write_text(diagnostic.read_text().replace("2,7,1,2,1,64,cache_hits,9\n", ""))
            result = read_capture(path, phase="all")
            analysis = result["diagnostic_analysis"]
            self.assertEqual(analysis["incomplete_frames"], {2: ["cache_hits"]})
            self.assertEqual(analysis["ratios"]["cache_hit_pct"], 0)
            self.assertIn("warmup/invalidated/unknown", analysis["groups"])
            self.assertTrue(any("Incomplete" in w for w in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
