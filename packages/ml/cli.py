"""Offline ML CLI. Never trains inside the API and never loads pickle/joblib."""
import argparse
import json
from pathlib import Path

from packages.ml.dataset import dataset_envelope, load_dataset, synthetic_dataset
from packages.ml.model import load_model
from packages.ml.storage import write_json


def main():
    parser = argparse.ArgumentParser(prog="python -m packages.ml.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Generate a clearly synthetic numeric demo dataset")
    demo.add_argument("--output", type=Path, required=True)
    demo.add_argument("--seed", type=int, default=42)
    demo.add_argument("--overwrite", action="store_true")
    training = commands.add_parser("train", help="Train with repository-disjoint split and export JSON artifact")
    training.add_argument("--dataset", type=Path, required=True)
    training.add_argument("--output", type=Path, required=True)
    training.add_argument("--seed", type=int, default=42)
    training.add_argument("--allow-demo", action="store_true")
    training.add_argument("--overwrite", action="store_true")
    inspect = commands.add_parser("inspect", help="Read saved model card and evaluation")
    inspect.add_argument("--model", type=Path, required=True)
    args = parser.parse_args()

    try:
        if args.command == "demo":
            dataset = synthetic_dataset(args.seed)
            envelope = dataset_envelope(dataset)
            write_json(args.output, envelope, overwrite=args.overwrite)
            print(f"SYNTHETIC DEMO: {len(dataset.rows)} rows; sha256={envelope['sha256']}")
        elif args.command == "train":
            from packages.ml.train import train
            dataset, sha = load_dataset(args.dataset)
            artifact = train(dataset, sha, seed=args.seed, allow_demo=args.allow_demo)
            write_json(args.output, artifact, overwrite=args.overwrite)
            print("SYNTHETIC DEMO — not real predictive quality" if dataset.source == "synthetic_demo" else "Manual-review dataset")
            print(f"Model version: {artifact['sha256']}")
            print(json.dumps(artifact["payload"]["report"]["holdout_metrics"], indent=2))
        else:
            model, version = load_model(args.model)
            print(json.dumps({"model_version": version, "source": model.source, "threshold": model.threshold, **model.report}, indent=2))
    except ImportError as exc:
        parser.exit(1, "Training dependency missing. Install apps/api/requirements-ml.txt.\n")
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.exit(1, f"ML command failed: {exc}\n")


if __name__ == "__main__":
    main()
