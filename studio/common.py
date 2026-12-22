"""Serialization, checksums, and validation for Studio files."""
import csv
import hashlib
import io
import json

def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fields = reader.fieldnames or []
        require(fields and len(fields) == len(set(fields)), "Missing or duplicate CSV columns")
        records = list(reader)
        require(all(None not in row and None not in row.values() for row in records), "Malformed CSV row")
        return records


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def csv_bytes(records, fields=None):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields or list(records[0]))
    writer.writeheader()
    for r in records:
        writer.writerow(
            {
                k: encode(v).decode() if isinstance(v, (list, dict)) else v
                for k, v in r.items()
            }
        )
    return out.getvalue().encode("utf-8-sig")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index(records, key=lambda x: x["global_id"]):
    out = {}
    for item in records:
        k = key(item)
        require(k not in out, f"Duplicate source key {k}")
        out[k] = item
    return out
