"""Review a down-the-line swing using visually verified P-position frame indices."""

import argparse
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np

MIN_VISIBILITY = 0.70
SHOULDERS = [11, 12]
HIPS = [23, 24]


def load_positions(path):
    positions = {p["position"]: p for p in json.loads(path.read_text(encoding="utf-8-sig"))["positions"]}
    ordered = [positions[f"P{i}"] for i in range(1, 11)]
    frames = [p["frame"] for p in ordered]
    if any(type(f) is not int or f < 1 for f in frames) or sorted(set(frames)) != frames:
        raise ValueError("P1–P10 must have strictly increasing, one-based frame indices.")
    return positions


def point(track, keypoints, index):
    lo = max(0, index - 1)
    landmarks = track.landmarks[lo:index + 2, keypoints]
    usable = landmarks[np.all(landmarks[:, :, 3] >= MIN_VISIBILITY, axis=1)]
    if len(usable) < 2:
        return None
    return np.median(usable[:, :, :2].mean(axis=1), axis=0) * [track.width, track.height]


def geometry(track, position, ball_sign):
    frame = position["frame"] - 1
    hips = point(track, HIPS, frame)
    shoulders = point(track, SHOULDERS, frame)
    if hips is None or shoulders is None:
        return None
    torso = shoulders - hips
    return {
        "hips": hips,
        "torso_length": float(np.linalg.norm(torso)),
        "lean": math.degrees(math.atan2(ball_sign * torso[0], -torso[1])),
    }


def read_swing(video, checkpoint_file, ffmpeg, ball_side):
    from analyzer.pose import extract_pose

    positions = load_positions(checkpoint_file)
    with tempfile.TemporaryDirectory(prefix="swing-coach-") as folder:
        proxy = Path(folder) / "upright.mp4"
        subprocess.run([
            ffmpeg, "-nostdin", "-v", "error", "-i", str(video),
            "-map", "0:v:0", "-vf", "scale=720:-2", "-fps_mode", "passthrough",
            "-an", "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", str(proxy),
        ], check=True)
        track = extract_pose(str(proxy), progress=False)
    if positions["P10"]["frame"] > track.n_frames:
        raise ValueError(f"Checkpoint falls outside the decoded video ({track.n_frames} frames).")
    sign = 1 if ball_side == "right" else -1
    geometry_by_phase = {key: geometry(track, p, sign) for key, p in positions.items()}
    address = geometry_by_phase["P1"]
    rows = []
    for key, position in positions.items():
        current = geometry_by_phase[key]
        shift = None
        if address and current and address["torso_length"] > 0:
            shift = 100 * sign * (current["hips"][0] - address["hips"][0]) / address["torso_length"]
        rows.append({
            "position": key,
            "frame": position["frame"],
            "time": position.get("timestamp_seconds"),
            "shift": shift,
            "lean": current["lean"] if current else None,
        })
    return rows


def value(number, fmt):
    return "—" if number is None else format(number, fmt)


def report(rows, reference, shot):
    by_phase = {row["position"]: row for row in rows}
    delivery = by_phase["P6"]
    impact = by_phase["P7"]
    top = by_phase["P4"]
    lines = ["# Down-the-line swing review", ""]
    if shot:
        lines.extend([f"**Reported shot** — {shot}", ""])
    lines.append("## What to check first")
    lines.append("")
    if delivery["shift"] is None or impact["shift"] is None:
        lines.append("The hip landmarks were too obscured for a delivery-to-impact comparison. Use a clip with a clear view of the golfer’s full body.")
    elif reference:
        baseline = next(row for row in reference if row["position"] == "P7")
        if baseline["shift"] is None:
            lines.append("The reference clip’s hip landmarks were too obscured at impact to compare hip motion.")
        else:
            delta = impact["shift"] - baseline["shift"]
            direction = "toward" if delta >= 0 else "away from"
            lines.append(
                f"Compared with the reference, the impact hip shift changed by "
                f"{abs(delta):.1f} percentage points {direction} the ball. "
                "Check whether the difference is visible and repeats on several misses."
            )
    else:
        lines.append(
            "Start with **hip depth through delivery and impact**. Compare the back edge of your hips "
            "at P1, P6, and P7, using a vertical line drawn behind your hips at address. "
            f"The measured hip-midpoint shifts from address were {delivery['shift']:+.1f}% "
            f"of address torso length at delivery and {impact['shift']:+.1f}% at impact. "
            "The midpoint and the back edge of the pelvis are different measurements. "
            "Use this shot as a baseline if strike and direction matched your intent."
        )
    lines.extend([
        "",
        "**Range test** — Film three centered shots and three examples of your usual miss with the "
        "same club, camera location, and aim. Compare P6 and P7. If the miss repeatedly shows your "
        "hips moving toward the ball relative to the centered shots, try three half-speed rehearsals "
        "with a chair lightly touching your hips at address. Let the trail hip brush it going back "
        "and the lead hip brush it coming through. Then hit five balls and check face strike and start line.",
        "",
        "## Checkpoint evidence",
        "",
    ])
    if top["time"] is not None and impact["time"] is not None:
        lines.extend([
            f"The top-to-impact interval is **{impact['time'] - top['time']:.2f} s**. "
            "This measures elapsed time. Transition abruptness would require a reliable motion or club trace.",
            "",
        ])
    lines.extend([
        "| Position | Frame | Time (s) | Hip midpoint toward ball (% of address torso length) | Torso lean toward ball (°) |",
        "|---|---:|---:|---:|---:|",
    ])
    for row in rows:
        lines.append(
            f"| {row['position']} | {row['frame']} | {value(row['time'], '.3f')} | "
            f"{value(row['shift'], '+.1f')} | {value(row['lean'], '+.1f')} |"
        )
    lines.extend([
        "",
        "Measurements are two-dimensional estimates from MediaPipe landmarks on three neighboring "
        "frames. Torso length is measured from the shoulder midpoint to the hip midpoint at address. A negative hip "
        "shift means movement away from the ball in the image. Keep camera angle and framing consistent "
        "when comparing clips. Clubface angle, club path, and strike location need separate evidence.",
    ])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("checkpoints", type=Path, help="P-position selection_manifest.json")
    parser.add_argument("--analyzer", required=True, type=Path, help="Path to mmcgrath4/golf-swing-analyzer")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ball-side", required=True, choices=["left", "right"], help="Side of the image where the ball sits relative to the golfer")
    parser.add_argument("--shot", help="Club, carry or total, strike, and ball flight as reported")
    parser.add_argument("--reference", nargs=2, type=Path, metavar=("VIDEO", "CHECKPOINTS"), help="Reference swing from the same camera setup and with the same club")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    import sys
    sys.path.insert(0, str(args.analyzer.resolve()))
    rows = read_swing(args.video, args.checkpoints, args.ffmpeg, args.ball_side)
    baseline = read_swing(*args.reference, args.ffmpeg, args.ball_side) if args.reference else None
    args.output.write_text(report(rows, baseline, args.shot), encoding="utf-8")


if __name__ == "__main__":
    main()
