"""Read-only capture of explicitly selected models already loaded in Creo."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from pdf_common import file_sha256


def capture(client, names, files=()):
    fingerprints = {}
    for path in map(Path, files):
        # Local file name may be .prt.1 etc.; use base through the CAD extension.
        n = path.name.lower()
        stem = next((n[:n.index(ext)+len(ext)] for ext in (".prt", ".asm", ".drw") if ext in n), None)
        if stem is None or stem in fingerprints:
            raise ValueError(f"Unrecognized or duplicate CAD file: {path}")
        fingerprints[stem] = {"filename": path.name, "sha256": file_sha256(path)}
    models = []
    for name in names:
        if not name.lower().endswith((".prt", ".asm", ".drw")):
            raise ValueError("Use explicit Creo session model names ending in .prt/.asm/.drw")
        obj = {"name": name, "fingerprint": fingerprints.get(name.lower()),
               "kind": name.rsplit(".", 1)[-1].upper(), "data": {}, "errors": {}}
        methods = {"dimensions": "dimension_list", "parameters": "parameter_list"}
        if obj["kind"] in ("PRT","ASM"):
            methods["features"] = "feature_list"
        for key, method in methods.items():
            try:
                obj["data"][key] = getattr(client, method)(file_=name)
            except Exception as exc:
                obj["errors"][key] = str(exc)
        models.append(obj)
    return {"schema_version": 1, "snapshot_source": "creopyson_read_only",
            "captured_utc": datetime.now(timezone.utc).isoformat(), "models": models,
            "warnings": ["File fingerprints describe supplied disk files, not proof of the active Creo revision.",
              "Verify exact drawing/model revision and associations manually or with a validated native API adapter.",
              "No automatic annotation-to-PDF mapping or full GD&T PMI extraction is claimed."]}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--files", nargs="*", default=[], help="Optional exact local CAD file paths for SHA256 fingerprints")
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=9056)
    a = ap.parse_args()
    import creopyson
    client = creopyson.Client(ip_adress="localhost", port=a.port)
    client.connect()
    try:
        snap = capture(client, a.models, a.files)
        Path(a.out).write_text(json.dumps(snap, indent=2, default=str, allow_nan=False), encoding="utf-8")
    finally:
        if hasattr(client, "disconnect"):
            client.disconnect()
    print("Read-only snapshot written:", a.out)


if __name__ == "__main__":
    main()
