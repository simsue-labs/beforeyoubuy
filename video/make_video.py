"""Build the Before You Buy demo video from four screenshots of the live cards.

~80 s, 1280x630, slow push-in on each frame, captions burned in.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
FR = HERE / "frames"
OUT = HERE / "beforeyoubuy-demo.mp4"
FONT = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

SHOTS = [
    ("gallery.png", 14.0, "Before You Buy - paste a Solana mint and get one card a newcomer can read"),
    ("alon.png", 18.0, "ALON launched hours ago - a $250 buy moves the price 22.7 percent - score 33/100"),
    ("jup.png", 18.0, "JUP - fixed supply and no freeze authority - top 10 hold 15 percent - score 100/100"),
    ("table.png", 16.0, "Every number names its source - Jupiter - GeckoTerminal from CoinGecko - Solana RPC"),
    ("gallery.png", 14.0, "The grade is a written list of deductions and not a model - simsue-labs.github.io/beforeyoubuy"),
]


def seg(img: Path, dur: float, tag: str) -> Path:
    out = HERE / f"_seg_{tag}.mp4"
    vf = ("scale=1280:-2,"
          "zoompan=z='min(zoom+0.0005,1.06)':d=%d:s=1280x630:fps=25,"
          "format=yuv420p" % int(dur * 25))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(img), "-t", str(dur),
                    "-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", str(out)], check=True)
    return out


def main() -> int:
    segs, t = [], 0.0
    caps = []
    for i, (name, dur, text) in enumerate(SHOTS):
        segs.append(seg(FR / name, dur, str(i)))
        caps.append((t, t + dur, text))
        t += dur
    lst = HERE / "_concat.txt"
    lst.write_text("".join(f"file '{s}'\n" for s in segs))
    base = HERE / "_base.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(base)], check=True)
    filters = []
    for start, end, text in caps:
        safe = text
        filters.append(f"drawtext=fontfile={FONT}:text='{safe}':fontcolor=white:fontsize=27:"
                       f"x=(w-text_w)/2:y=h-70:box=1:boxcolor=black@0.72:boxborderw=16:"
                       f"enable='between(t,{start},{end})'")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(base), "-vf", ",".join(filters),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(OUT)], check=True)
    for f in [*segs, lst, base]:
        Path(f).unlink(missing_ok=True)
    print(OUT, OUT.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
