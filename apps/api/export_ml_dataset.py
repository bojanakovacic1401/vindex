"""Run from project root: python apps/api/export_ml_dataset.py --repo-id ..."""
import argparse
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app.core.database import SessionLocal
from app.services.datasets import build_dataset
from packages.ml.dataset import dataset_envelope
from packages.ml.storage import write_json


def main():
    parser = argparse.ArgumentParser(description="Export explicitly authorized, manually labeled numeric PR snapshots.")
    parser.add_argument("--repo-id", action="append", type=UUID, required=True)
    parser.add_argument("--license-note", required=True)
    parser.add_argument("--authorized", action="store_true", help="Confirm permission to use selected repos for this experiment.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    if not args.authorized:
        parser.error("--authorized is required; public access is not by itself consent or a data license.")
    try:
        with SessionLocal() as db:
            data = build_dataset(db, args.repo_id, args.license_note)
        envelope = dataset_envelope(data)
        write_json(args.output, envelope, overwrite=args.overwrite)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Export failed: {exc}\n")
    print(f"Exported {len(data.rows)} unique labeled snapshots; sha256={envelope['sha256']}")


if __name__ == "__main__":
    main()
