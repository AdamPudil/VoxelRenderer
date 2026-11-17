#!/usr/bin/env python3
"""Build and alternate matched stationary renderer captures; never declare a speedup."""
import argparse
import itertools
import json
from pathlib import Path
import subprocess
import sys

from compare_profiles import read_capture

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = ("vector-world-headers", "primary-chunk-cache")


def make_plan(args):
    output = args.output.resolve()
    builds = []
    for variant in ("baseline", "candidate"):
        command = [args.zig, "build", "-Doptimize=ReleaseSafe", "--prefix", str(output / variant)]
        command += [f"-D{switch}={'true' if variant == 'candidate' and switch == args.experiment else 'false'}"
                    for switch in EXPERIMENTS]
        if args.global_cache_dir:
            command += ["--global-cache-dir", str(args.global_cache_dir.resolve())]
        builds.append({"variant": variant, "command": command})
    captures = []
    for lighting, uploads in itertools.product(args.lighting, args.uploads):
        case = f"{lighting}-{uploads}"
        for repeat in range(args.repetitions):
            # AB, BA, AB: alternate which variant gets the first run as well as
            # keeping each pair adjacent. Builds finish before any measurement.
            order = ("baseline", "candidate") if repeat % 2 == 0 else ("candidate", "baseline")
            for variant in order:
                path = output / f"{case}-{variant}-{repeat + 1}.csv"
                command = [str(output / variant / "bin" / "voxel"), f"--world={args.world}",
                           f"--lighting={lighting}", f"--uploads={uploads}", "--shader=rtx3060",
                           f"--camera={args.camera}", f"--camera-angles={args.camera_angles}",
                           f"--framebuffer={args.framebuffer}", f"--benchmark-frames={args.frames}",
                           f"--benchmark-warmup={args.warmup}", f"--benchmark-settle={args.settle}",
                           f"--benchmark-max-frames={args.max_frames}", "--swap-interval=0",
                           f"--profile-csv={path}"]
                captures.append({"case": case, "variant": variant, "repeat": repeat + 1,
                                 "path": str(path), "command": command})
    return {"experiment": args.experiment, "cwd": str(ROOT), "builds": builds, "captures": captures,
            "complete": False, "note": "Stationary coverage only. RTX measurements require correctness checks and representative scenes before acceptance."}


def checked_configuration(capture, args):
    report = read_capture(capture["path"])
    metadata = report["metadata"] or {}
    config = metadata.get("configuration", {})
    if not (metadata.get("result") or {}).get("complete") or report["selected_frames"] != args.frames:
        raise ValueError(f"Incomplete benchmark: {capture['path']}")
    if report["missing_gpu_frames"] or report["missing_cpu_frames"]:
        raise ValueError(f"Missing timing samples: {capture['path']}")
    if len(report["poses"]) != 1 or len(report["geometry_revisions"]) != 1 or len(report["light_revisions"]) != 1:
        raise ValueError(f"Unstable camera or published revisions: {capture['path']}")
    if "RTX 3060" not in config.get("gpu", ""):
        raise ValueError("This experiment requires the plan's RTX 3060; software timings are not acceptance data.")
    if config.get("build_source_sha256") != config.get("runtime_source_sha256"):
        raise ValueError("Source changed between build and capture; rebuild both variants.")
    if config.get("benchmark", {}).get("diagnostic_stride") != 0:
        raise ValueError("Production timing must have diagnostics disabled.")
    # Compare everything except the deliberately varied switch, including dirty
    # source identity, assets, driver, scene settings and the actual camera pose.
    for switch in EXPERIMENTS:
        key = switch.replace("-", "_")
        expected = capture["variant"] == "candidate" and switch == args.experiment
        if config.get(key) is not expected:
            raise ValueError(f"Unexpected {key} in {capture['path']}")
    config = json.loads(json.dumps(config))
    config.pop(args.experiment.replace("-", "_"))
    if args.experiment == "primary-chunk-cache":
        config.get("lighting_features", {}).pop("primary_chunk_cache", None)
    return {"configuration": config, "poses": report["poses"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=EXPERIMENTS)
    parser.add_argument("--output", type=Path, required=True, help="new directory; existing captures are never overwritten")
    parser.add_argument("--dry-run", action="store_true", help="print all build/capture commands as JSON without writing or running")
    parser.add_argument("--zig", default="zig")
    parser.add_argument("--global-cache-dir", type=Path)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--frames", type=int, default=300)
    parser.add_argument("--warmup", type=int, default=120)
    parser.add_argument("--settle", type=int, default=60)
    parser.add_argument("--max-frames", type=int, default=10000)
    parser.add_argument("--world", choices=["terrain", "test-scene"], default="terrain")
    parser.add_argument("--camera", default="100,453,100")
    parser.add_argument("--camera-angles", default="3.14,-0.15")
    parser.add_argument("--framebuffer", default="1920x1008")
    parser.add_argument("--lighting", choices=["face", "direct"], nargs="+", default=["face", "direct"])
    parser.add_argument("--uploads", choices=["incremental", "snapshot"], nargs="+", default=["incremental", "snapshot"])
    args = parser.parse_args()
    if args.repetitions < 3 or args.frames < 300 or args.warmup < 1 or args.settle < 1 or args.max_frames <= args.frames + args.warmup + args.settle:
        parser.error("Require >=3 repetitions, >=300 measured frames, positive warm-up/settling and enough maximum frames.")
    if len(set(args.lighting)) != len(args.lighting) or len(set(args.uploads)) != len(args.uploads):
        parser.error("Lighting/upload cases must be unique.")
    plan = make_plan(args)
    if args.dry_run:
        print(json.dumps(plan, indent=2))
        return
    try:
        args.output.mkdir(parents=True, exist_ok=False)
        manifest = args.output / "experiment.json"
        manifest.write_text(json.dumps(plan, indent=2) + "\n")
        for build in plan["builds"]:
            print(f"Building {build['variant']}", flush=True)
            with (args.output / f"build-{build['variant']}.log").open("w") as log:
                subprocess.run(build["command"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
        references = {}
        for capture in plan["captures"]:
            print(f"Capturing {Path(capture['path']).name}", flush=True)
            with Path(capture["path"] + ".log").open("w") as log:
                subprocess.run(capture["command"], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
            config = checked_configuration(capture, args)
            if capture["case"] in references and config != references[capture["case"]]:
                raise ValueError(f"Unmatched configuration in {capture['path']}; inspect metadata before comparing.")
            references[capture["case"]] = config
            capture["complete"] = True
            manifest.write_text(json.dumps(plan, indent=2) + "\n")
        for case in references:
            paths = [c["path"] for c in plan["captures"] if c["case"] == case]
            with (args.output / f"{case}-comparison.json").open("w") as report:
                subprocess.run([sys.executable, str(ROOT / "utils/compare_profiles.py"), *paths, "--json"],
                               cwd=ROOT, stdout=report, check=True)
        plan["complete"] = True
        manifest.write_text(json.dumps(plan, indent=2) + "\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Experiment stopped: {error}\nCaptures/logs remain in {args.output}; no acceptance is claimed.\n")
    print(f"Captures complete: {args.output}. Review variability, tails, memory and scene coverage before acceptance.")


if __name__ == "__main__":
    main()
