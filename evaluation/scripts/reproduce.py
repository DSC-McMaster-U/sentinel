"""Run each declared comparison twice, check case-level equality, and save results."""

import argparse
import contextlib
import hashlib
import io
import json
import tempfile
from pathlib import Path

import run_evaluation as harness


def reproduce(output_dir: Path) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    actual_dir = output_dir / "actual"
    scenarios = {
        "mock-full": ["--runner", "runners:mock_review"],
        "mock-cicd": ["--runner", "runners:mock_review", "--case-pattern", "cicd-*"],
        "real-cicd": ["--runner", "runners:cicd_review", "--case-pattern", "cicd-*",
                      "--save-actual-dir", str(actual_dir)],
        "real-coverage": ["--runner", "runners:cicd_review", "--save-actual-dir", str(actual_dir)],
    }
    summary = {"runs": {}, "saved_output_replay": False}
    with tempfile.TemporaryDirectory(prefix="sentinel-evaluation-") as temporary:
        for name, options in scenarios.items():
            first = output_dir / f"{name}.json"
            second = Path(temporary) / f"{name}.json"
            outputs = []
            snapshots = []
            codes = []
            for destination in (first, second):
                with contextlib.redirect_stdout(io.StringIO()):
                    code = harness.main([*options, "--matching-mode", "exact", "--min-severity", "low",
                                         "--json-out", str(destination)])
                if code not in (0, 1):
                    raise RuntimeError(f"{name}: configuration/dataset failure (exit {code})")
                codes.append(code)
                outputs.append(json.loads(destination.read_text(encoding="utf-8")))
                snapshots.append({p.name: p.read_bytes() for p in actual_dir.glob("*.json")})
            if codes[0] != codes[1] or outputs[0] != outputs[1] or snapshots[0] != snapshots[1]:
                raise RuntimeError(f"{name}: repeated runs differ")
            summary["runs"][name] = {
                "report": first.name, "runner": options[1], "equivalent_runs": True,
                "exit_code": codes[0], "metrics": outputs[0]["metrics"],
                "sha256": hashlib.sha256(first.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
            }
        replay = Path(temporary) / "replay.json"
        with contextlib.redirect_stdout(io.StringIO()):
            harness.main(["--actual-dir", str(actual_dir), "--case-pattern", "cicd-*", "--json-out", str(replay)])
        replayed = json.loads(replay.read_text(encoding="utf-8"))
        real = json.loads((output_dir / "real-cicd.json").read_text(encoding="utf-8"))
        if replayed["metrics"] != real["metrics"] or replayed["cases"] != real["cases"]:
            raise RuntimeError("Saved outputs differ from the live CI/CD run")
        summary["saved_output_replay"] = True
    (output_dir / "reproducibility.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8", newline="\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=harness.EVALUATION_DIR / "results")
    summary = reproduce(parser.parse_args().output_dir)
    for name, run in summary["runs"].items():
        metrics = run["metrics"]
        print(f"{name}: two identical runs, {metrics['evaluated_cases']}/{metrics['cases']} evaluated, "
              f"{metrics['errors']} errors, TP={metrics['true_positives']} "
              f"FP={metrics['false_positives']} FN={metrics['false_negatives']}")
    print("Saved-output replay matches the real CI/CD run.")


if __name__ == "__main__":
    main()
