"""Write a coach sidecar from ten visually verified contact-sheet frame numbers."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="The contact-sheet folder's manifest.json")
    parser.add_argument("frames", nargs=10, type=int, metavar="FRAME", help="P1 through P10 in order")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    by_index = {frame["index"]: frame for frame in manifest["frames"]}
    if sorted(set(args.frames)) != args.frames or any(frame not in by_index for frame in args.frames):
        parser.error("Choose ten valid frame numbers in increasing order.")
    clip = Path(manifest["source"])
    sidecar = clip.with_name(clip.name + ".positions.json")
    temporary = sidecar.with_suffix(".tmp")
    positions = [
        {"position": f"P{i}", "frame": frame,
         "timestamp_seconds": by_index[frame].get("timestamp_seconds")}
        for i, frame in enumerate(args.frames, 1)
    ]
    temporary.write_text(json.dumps({"positions": positions}, indent=2) + "\n", encoding="utf-8")
    temporary.replace(sidecar)
    print(sidecar)


if __name__ == "__main__":
    main()
