"""Collect render pipeline observations for an offline Metal cache seed."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


SEED = re.compile(r"seed-(vertex|fragment) lib=([0-9a-f]{64}) opt=(\d+) name-bytes=([0-9a-f]+)")
DESCRIPTOR = re.compile(r" (samples|topo|ds|c[0-7]|a(?:[12]?\d|30))=([\d:/]+)(?= |$)")
LIBRARY_HASH_LIMIT = 0x40000000  # NativeBridgeMetalFrontend.mm hashes at most 1 GiB.


def collect(paths):
    observations = {}
    skipped = 0
    for path in paths:
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                header, *fields = line.rstrip("\n").split(" | ")
                if not header.startswith("R ") or " ok=1 " not in header:
                    continue
                stages = {}
                identities = {}
                try:
                    for field in fields:
                        match = SEED.fullmatch(field)
                        if match:
                            stage, library, options, name = match.groups()
                            identities[stage] = {
                                "library_sha256": library,
                                "options": int(options),
                                "source_function": bytes.fromhex(name).decode("utf-8"),
                            }
                        elif field.startswith(("v ", "f ")):
                            marker, name, *constants = field.split()
                            if name != "-":
                                stages["vertex" if marker == "v" else "fragment"] = {
                                    "function": name,
                                    "constants": constants,
                                }
                except ValueError:
                    skipped += 1
                    continue
                descriptor = dict(DESCRIPTOR.findall(header.partition(" label=")[0]))
                if not {"samples", "topo", "ds"} <= descriptor.keys() or "vertex" not in stages:
                    skipped += 1
                    continue
                # Color and vertex attachment descriptors appear after the label.
                for key, value in DESCRIPTOR.findall(header):
                    if key.startswith(("a", "c")):
                        descriptor[key] = value
                if stages.keys() != identities.keys():
                    skipped += 1
                    continue
                for stage in stages:
                    stages[stage].update(identities[stage])
                recipe = {"descriptor": descriptor, "stages": stages}
                key = json.dumps(recipe, sort_keys=True)
                item = observations.setdefault(key, {"pipeline": recipe, "observations": 0})
                item["observations"] += 1
    return {
        "version": 1,
        "skipped_without_complete_identity": skipped,
        "render_pipelines": sorted(
            observations.values(), key=lambda item: (-item["observations"], json.dumps(item["pipeline"], sort_keys=True))
        ),
    }


def resolve_libraries(corpus, root):
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"{root} is not a root directory")
    wanted = {
        function["library_sha256"]
        for item in corpus["render_pipelines"]
        for function in item["pipeline"]["stages"].values()
    }
    found = {}
    if wanted:
        for path in sorted(root.rglob("*.metallib")):
            if not path.is_file() or not path.resolve().is_relative_to(root):
                continue
            with path.open("rb") as stream:
                magic = stream.read(4)
                if magic not in (b"MTLB", bytes.fromhex("cafebabe")):
                    continue
                digest = hashlib.sha256(magic)
                remaining = LIBRARY_HASH_LIMIT - len(magic)
                while remaining:
                    chunk = stream.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        break
                    digest.update(chunk)
                    remaining -= len(chunk)
            sha = digest.hexdigest()
            if sha in wanted:
                found[sha] = path.relative_to(root).as_posix()
                wanted.remove(sha)
                if not wanted:
                    break
    corpus["root_libraries"] = found
    corpus["missing_root_libraries"] = sorted(wanted)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journals", nargs="+", type=Path)
    parser.add_argument("--root", type=Path, help="resolve captured library hashes against an unpacked iOS root")
    args = parser.parse_args()
    corpus = collect(args.journals)
    if args.root:
        resolve_libraries(corpus, args.root)
    json.dump(corpus, sys.stdout, indent=2)
    print()
