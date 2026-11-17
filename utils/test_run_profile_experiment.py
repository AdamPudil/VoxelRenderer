import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from run_profile_experiment import ROOT, checked_configuration, make_plan


def options(output, experiment="vector-world-headers"):
    return argparse.Namespace(output=Path(output), experiment=experiment, zig="zig", global_cache_dir=None,
                              lighting=["face", "direct"], uploads=["incremental", "snapshot"],
                              repetitions=3, frames=300, warmup=120, settle=60, max_frames=10000,
                              world="terrain", camera="100,453,100", camera_angles="3.14,-0.15", framebuffer="1920x1008")


class ExperimentTests(unittest.TestCase):
    def test_independent_switches_and_alternating_order(self):
        for experiment in ("vector-world-headers", "primary-chunk-cache"):
            plan = make_plan(options("/tmp/unused-profile-plan", experiment))
            self.assertEqual(len(plan["captures"]), 24)
            self.assertEqual([c["variant"] for c in plan["captures"][:6]],
                             ["baseline", "candidate", "candidate", "baseline", "baseline", "candidate"])
            self.assertEqual(len({c["path"] for c in plan["captures"]}), 24)
            self.assertIn(f"-D{experiment}=false", plan["builds"][0]["command"])
            self.assertIn(f"-D{experiment}=true", plan["builds"][1]["command"])
            for capture in plan["captures"]:
                self.assertFalse(any("diagnostics" in arg for arg in capture["command"]))

    def test_dry_run_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as root:
            output = Path(root) / "new"
            result = subprocess.run([sys.executable, str(ROOT / "utils/run_profile_experiment.py"),
                                     "vector-world-headers", "--output", str(output), "--dry-run"],
                                    text=True, capture_output=True, check=True)
            self.assertEqual(len(json.loads(result.stdout)["captures"]), 24)
            self.assertFalse(output.exists())

    def test_validation_allows_only_intended_switch_and_rejects_bad_samples(self):
        args = options("/tmp/unused-profile-plan", "primary-chunk-cache")
        config = {"gpu": "NVIDIA GeForce RTX 3060/PCIe/SSE2", "build_source_sha256": "same",
                  "runtime_source_sha256": "same", "benchmark": {"diagnostic_stride": 0},
                  "vector_world_headers": False, "primary_chunk_cache": False,
                  "lighting_features": {"primary_chunk_cache": False}}
        report = {"metadata": {"configuration": config, "result": {"complete": True}},
                  "selected_frames": 300, "missing_gpu_frames": [], "missing_cpu_frames": [],
                  "poses": [[1, 2, 3]], "geometry_revisions": [1], "light_revisions": [1]}
        with patch("run_profile_experiment.read_capture", return_value=report):
            before = checked_configuration({"path": "baseline.csv", "variant": "baseline"}, args)
            config["primary_chunk_cache"] = True
            config["lighting_features"]["primary_chunk_cache"] = True
            after = checked_configuration({"path": "candidate.csv", "variant": "candidate"}, args)
            self.assertEqual(before, after)
            for key, value in [("gpu", "llvmpipe"), ("runtime_source_sha256", "changed"),
                               ("vector_world_headers", True)]:
                original = config[key]
                config[key] = value
                with self.assertRaises(ValueError):
                    checked_configuration({"path": "candidate.csv", "variant": "candidate"}, args)
                config[key] = original
            report["missing_gpu_frames"] = [42]
            with self.assertRaises(ValueError):
                checked_configuration({"path": "candidate.csv", "variant": "candidate"}, args)


if __name__ == "__main__":
    unittest.main()
