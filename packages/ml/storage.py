"""Local JSON artifacts: corruption checks, bounded reads, and no executable deserialization."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

MAX_JSON_BYTES = 32 * 1024 * 1024


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def seal(payload: dict) -> dict:
    return {"sha256": digest(payload), "payload": payload}


def unseal(value: dict) -> dict:
    if not isinstance(value, dict) or set(value) != {"sha256", "payload"} or not isinstance(value["payload"], dict):
        raise ValueError("Invalid JSON envelope")
    if value["sha256"] != digest(value["payload"]):
        raise ValueError("Artifact checksum mismatch")
    return value["payload"]


def load_json(path: Path) -> dict:
    with Path(path).open("rb") as file:
        data = file.read(MAX_JSON_BYTES + 1)
    if len(data) > MAX_JSON_BYTES:
        raise ValueError("JSON artifact exceeds size limit")
    return json.loads(data)


def write_json(path: Path, value: dict, *, overwrite: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False).encode("utf-8") + b"\n"
    if len(data) > MAX_JSON_BYTES:
        raise ValueError("JSON artifact exceeds size limit")
    temp = None
    try:
        # Write in the same directory; replacement is atomic. Refuse overwrite by default.
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".vindex-", delete=False) as file:
            temp = Path(file.name)
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
        if overwrite:
            os.replace(temp, path)
        elif os.name == "nt":
            # Windows rename refuses an existing destination; same-volume operation.
            os.rename(temp, path)
        else:
            # POSIX rename overwrites; use an atomic hard-link create instead.
            os.link(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
