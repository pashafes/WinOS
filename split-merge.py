#!/usr/bin/env python3
"""
filesplit.py - split a large file into fixed-size parts and join them back
losslessly (verified with SHA-256).

Usage:
  python filesplit.py                          (interactive prompts)
  python filesplit.py split BIGFILE 100MB [-o OUTDIR]
  python filesplit.py join  OUTDIR_OR_PART_OR_MANIFEST [-o OUTPUT_DIR] [--force]

Sizes: plain bytes (1048576) or with a unit: 500KB, 100MB, 1.5GB, 2GiB.
All units are 1024-based (1MB = 1024*1024 bytes).

Files are streamed in 4 MiB blocks, so memory use stays tiny no matter how
large the file is.
"""

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

BUF = 4 * 1024 * 1024
MANIFEST_SUFFIX = ".manifest.json"
UNITS = {
    "": 1, "b": 1,
    "k": 1024, "kb": 1024, "kib": 1024,
    "m": 1024**2, "mb": 1024**2, "mib": 1024**2,
    "g": 1024**3, "gb": 1024**3, "gib": 1024**3,
    "t": 1024**4, "tb": 1024**4, "tib": 1024**4,
}


def parse_size(text):
    m = re.fullmatch(r"\s*([\d.]+)\s*([a-zA-Z]*)\s*", str(text))
    if not m or m.group(2).lower() not in UNITS:
        raise ValueError(f"Invalid size: {text!r} (try 100MB, 1.5GB, 500KB)")
    size = int(float(m.group(1)) * UNITS[m.group(2).lower()])
    if size < 1:
        raise ValueError("Size must be at least 1 byte")
    return size


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.2f} {unit}"
        n /= 1024


def progress(done, total, label):
    pct = 100 if total == 0 else done * 100 // total
    sys.stdout.write(f"\r{label}: {pct:3d}%  ({human(done)} / {human(total)})")
    sys.stdout.flush()


def clean_path(p):
    # Strips quotes (Windows drag-and-drop / "Copy as path")
    return Path(str(p).strip().strip('"').strip("'"))


# ----------------------------------------------------------------- split
def split_file(src, part_size, outdir=None):
    src = clean_path(src)
    if not src.is_file():
        raise FileNotFoundError(f"Not a file: {src}")
    outdir = clean_path(outdir) if outdir else src.parent / (src.name + "_parts")
    outdir.mkdir(parents=True, exist_ok=True)

    total = src.stat().st_size
    count = max(1, math.ceil(total / part_size))
    width = max(4, len(str(count)))
    sha = hashlib.sha256()
    parts = []
    done = 0

    with src.open("rb") as f:
        for i in range(1, count + 1):
            name = f"{src.name}.part{i:0{width}d}"
            written = 0
            with (outdir / name).open("wb") as out:
                while written < part_size:
                    data = f.read(min(BUF, part_size - written))
                    if not data:
                        break
                    out.write(data)
                    sha.update(data)
                    written += len(data)
                    done += len(data)
                    progress(done, total, "Splitting")
            parts.append({"name": name, "size": written})

    manifest = {
        "format": 1,
        "original_name": src.name,
        "original_size": total,
        "part_size": part_size,
        "sha256": sha.hexdigest(),
        "parts": parts,
    }
    mpath = outdir / (src.name + MANIFEST_SUFFIX)
    mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    progress(total, total, "Splitting")
    print(f"\nCreated {len(parts)} part(s) in {outdir}")
    print(f"Manifest: {mpath.name}  (keep it with the parts - it verifies the join)")
    return outdir


# ------------------------------------------------------------------ join
def find_manifest(p):
    if p.is_dir():
        found = list(p.glob("*" + MANIFEST_SUFFIX))
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            raise RuntimeError(f"Multiple manifests in {p}; point to one directly.")
        return None
    if p.name.endswith(MANIFEST_SUFFIX):
        return p
    m = re.fullmatch(r"(.+)\.part\d+", p.name)
    if m:
        cand = p.with_name(m.group(1) + MANIFEST_SUFFIX)
        if cand.exists():
            return cand
    return None


def join_files(src, outdir=None, force=False):
    src = clean_path(src)
    if not src.exists():
        raise FileNotFoundError(f"Not found: {src}")

    mpath = find_manifest(src)
    if mpath:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        base = mpath.parent
        name = manifest["original_name"]
        part_paths = [base / p["name"] for p in manifest["parts"]]
        for path, p in zip(part_paths, manifest["parts"]):
            if not path.is_file():
                raise FileNotFoundError(f"Missing part: {path.name}")
            if path.stat().st_size != p["size"]:
                raise RuntimeError(
                    f"Part {path.name} has wrong size "
                    f"({path.stat().st_size} vs expected {p['size']})."
                )
        expected_hash = manifest["sha256"]
        expected_size = manifest["original_size"]
    else:
        # Fallback: no manifest, join sibling parts in order (no verification)
        m = re.fullmatch(r"(.+)\.part\d+", src.name)
        if not m:
            raise RuntimeError("No manifest found and input is not a .partNNNN file.")
        name, base = m.group(1), src.parent
        part_paths = sorted(
            p for p in base.iterdir() if re.fullmatch(re.escape(name) + r"\.part\d+", p.name)
        )
        expected_hash = expected_size = None
        print("Warning: no manifest found; joining without verification.")

    outdir = clean_path(outdir) if outdir else base
    outdir.mkdir(parents=True, exist_ok=True)
    target = outdir / name
    if target.exists() and not force:
        raise FileExistsError(f"{target} already exists (use --force to overwrite).")

    tmp = target.with_name(target.name + ".tmp")
    total = sum(p.stat().st_size for p in part_paths)
    sha = hashlib.sha256()
    done = 0
    try:
        with tmp.open("wb") as out:
            for path in part_paths:
                with path.open("rb") as f:
                    while True:
                        data = f.read(BUF)
                        if not data:
                            break
                        out.write(data)
                        sha.update(data)
                        done += len(data)
                        progress(done, total, "Joining")
        progress(total, total, "Joining")
        print()
        if expected_size is not None and done != expected_size:
            raise RuntimeError(f"Size mismatch: got {done}, expected {expected_size}.")
        if expected_hash is not None and sha.hexdigest() != expected_hash:
            raise RuntimeError("SHA-256 mismatch: a part is corrupted.")
        tmp.replace(target)
    except Exception:
        if tmp.exists():
            tmp.unlink()
        raise

    print(f"Rebuilt {target}" + ("  [SHA-256 verified OK]" if expected_hash else ""))
    return target


# ------------------------------------------------------------------- CLI
def interactive():
    mode = input("Split or join? [s/j]: ").strip().lower()
    if mode.startswith("s"):
        src = input("File to split: ")
        size = parse_size(input("Part size (e.g. 100MB): "))
        out = input("Output folder (blank = <file>_parts): ").strip() or None
        split_file(src, size, out)
    elif mode.startswith("j"):
        src = input("Parts folder, any .part file, or manifest: ")
        out = input("Output folder (blank = same as parts): ").strip() or None
        join_files(src, out)
    else:
        print("Please enter s or j.")


def main():
    if len(sys.argv) == 1:
        interactive()
        return
    ap = argparse.ArgumentParser(description="Split and join large files losslessly.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("split", help="split a file into parts")
    sp.add_argument("file")
    sp.add_argument("size", help="part size, e.g. 100MB")
    sp.add_argument("-o", "--out", help="output folder")

    jp = sub.add_parser("join", help="join parts back into the original file")
    jp.add_argument("source", help="parts folder, a .part file, or the manifest")
    jp.add_argument("-o", "--out", help="output folder for the rebuilt file")
    jp.add_argument("--force", action="store_true", help="overwrite existing file")

    args = ap.parse_args()
    if args.cmd == "split":
        split_file(args.file, parse_size(args.size), args.out)
    else:
        join_files(args.source, args.out, args.force)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, KeyError) as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)