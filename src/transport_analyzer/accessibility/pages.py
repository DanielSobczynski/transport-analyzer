"""Stage a compact, allowlisted Pages directory without publishing it."""

import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

STATIC = (
    "index.html",
    "app.css",
    "app.mjs",
    "data-reader.mjs",
    "vendor/maplibre-gl.js",
    "vendor/maplibre-gl.css",
    "vendor/maplibre-license.txt",
    "data/profiles.json",
)


def stage(site, destination):
    if destination.exists():
        raise FileExistsError(
            f"Choose a new directory or move the previous build: {destination}"
        )
    catalog = json.loads((site / "data/manifest.json").read_bytes())
    if not catalog["scenarios"]:
        raise ValueError("Empty catalogue")
    assets = [*catalog["layers"].values(), *(s["times"] for s in catalog["scenarios"])]
    with TemporaryDirectory(dir=destination.parent) as tmp:
        root = Path(tmp) / "pages"
        for name in STATIC:
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(site / name, path)
        seen = {}
        for entry in assets:
            name = entry["file"]
            if Path(name).name != name or not name.endswith((".bin", ".geojson")):
                raise ValueError(f"Invalid asset name: {name}")
            key = (name, entry["bytes"], entry["sha256"])
            if key not in seen:
                raw = (site / "data" / name).read_bytes()
                if (
                    len(raw) != entry["bytes"]
                    or hashlib.sha256(raw).hexdigest() != entry["sha256"]
                ):
                    raise ValueError(f"Invalid asset: {name}")
                packed = gzip.compress(raw, compresslevel=6, mtime=0)
                filename = hashlib.sha256(packed).hexdigest() + ".bin"
                (root / "data" / filename).write_bytes(packed)
                seen[key] = (filename, len(packed))
            entry["file"], entry["packed_bytes"] = seen[key]
            entry["encoding"] = "gzip"
        (root / "data/manifest.json").write_text(
            json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
        original = sum(k[1] for k in seen)
        compressed = sum(p.stat().st_size for p in (root / "data").glob("*.bin"))
        total = sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
        root.rename(destination)
    return {"unique_input_bytes": original, "compressed_bytes": compressed, "site_bytes": total}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("pages"))
    args = parser.parse_args()
    print(json.dumps(stage(args.site, args.out), indent=2))


if __name__ == "__main__":
    main()
