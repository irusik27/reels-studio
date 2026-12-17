"""Додати мем у бібліотеку memes/ (ТІЛЬКИ власні матеріали Ірини, AI-генерація або безкоштовні стоки).

Використання:
  python3 scripts/meme.py "<посилання або шлях>" --emotion "здивування" --tags "шок,вау" [--start 1.2] [--fit blur]
  python3 scripts/meme.py --remove <id>
Результат: memes/<slug>.mp4 (≤3 с, 720x1280, 30 fps, звук −14 LUFS) + запис у memes/index.json.
Скачане видаляється одразу після обробки.
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RAW, MEMES, MEME_W, MEME_H, MEME_MAX, FPS, slugify, probe, read_json, write_json
from prep import download

INDEX = os.path.join(MEMES, "index.json")


def audible(path, start, length):
    """Чи є в мема реальний звук (а не тиша на доріжці)."""
    r = subprocess.run(["ffmpeg", "-v", "info", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", path,
                        "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "max_volume:" in line:
            return float(line.split("max_volume:")[1].split()[0]) > -45
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?")
    ap.add_argument("--emotion", default="")
    ap.add_argument("--tags", default="", help="через кому")
    ap.add_argument("--slug", default="")
    ap.add_argument("--start", type=float, default=0.0, help="з якої секунди брати шматок")
    ap.add_argument("--length", type=float, default=MEME_MAX)
    ap.add_argument("--fit", choices=["cover", "blur"], default="cover",
                    help="cover — обрізати під 9:16; blur — вписати цілком на розмитому фоні (для горизонтальних)")
    ap.add_argument("--remove", default="", help="видалити мем за id")
    a = ap.parse_args()

    items = read_json(INDEX, [])
    if a.remove:
        it = next((i for i in items if i["id"] == a.remove), None)
        if not it:
            sys.exit(f"НЕМАЄ_МЕМА {a.remove}")
        f = os.path.join(os.path.dirname(MEMES), it["file"])
        if os.path.exists(f):
            os.remove(f)
        write_json(INDEX, [i for i in items if i["id"] != a.remove])
        print(f"ВИДАЛЕНО {a.remove}")
        return
    if not a.source or not a.emotion:
        sys.exit("Потрібні посилання і --emotion.")

    tags = [t.strip().lower() for t in a.tags.split(",") if t.strip()]
    base = slugify(a.slug or " ".join([a.emotion] + tags[:1]), 30)
    slug, n = base, 2
    ids = {i["id"] for i in items}
    while slug in ids or os.path.exists(os.path.join(MEMES, slug + ".mp4")):
        slug, n = f"{base}-{n}", n + 1

    tmp_id = "meme-" + slug
    try:
        src = download(a.source, tmp_id)
        dur, has_audio = probe(src)
        start = max(0.0, min(a.start, max(0.0, dur - 0.3)))
        length = round(min(a.length, MEME_MAX, dur - start), 3)
        if length < 0.3:
            sys.exit("ЗАКОРОТКИЙ: у відео немає щонайменше 0,3 с після вказаного початку.")
        has_audio = has_audio and audible(src, start, length)

        if a.fit == "blur":
            vf = (f"[0:v]split[a][b];[a]scale={MEME_W}:{MEME_H}:force_original_aspect_ratio=increase,"
                  f"crop={MEME_W}:{MEME_H},boxblur=20:2,eq=brightness=-0.08[bg];"
                  f"[b]scale={MEME_W}:{MEME_H}:force_original_aspect_ratio=decrease[fg];"
                  f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={FPS},format=yuv420p[v]")
        else:
            vf = (f"[0:v]scale={MEME_W}:{MEME_H}:force_original_aspect_ratio=increase,crop={MEME_W}:{MEME_H},"
                  f"setsar=1,fps={FPS},format=yuv420p[v]")
        os.makedirs(MEMES, exist_ok=True)
        out = os.path.join(MEMES, slug + ".mp4")
        cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", src,
               "-filter_complex", vf, "-map", "[v]", "-c:v", "libx264", "-preset", "medium", "-crf", "24"]
        if has_audio:
            cmd += ["-map", "0:a:0", "-af", "loudnorm=I=-14:TP=-1.5,aresample=48000", "-c:a", "aac", "-b:a", "128k",
                    "-ac", "2"]
        cmd += ["-movflags", "+faststart", out]
        subprocess.run(cmd, check=True)
        real, _ = probe(out)
    finally:
        shutil.rmtree(os.path.join(RAW, tmp_id), ignore_errors=True)

    item = {"id": slug, "file": f"memes/{slug}.mp4", "tags": tags, "emotion": a.emotion.strip().lower(),
            "duration": round(real, 2), "has_audio": bool(has_audio)}
    items = [i for i in items if i["id"] != slug] + [item]
    write_json(INDEX, items)
    print(f"МЕМ {slug} · {item['duration']} с · звук: {'так' if has_audio else 'ні'} · {out}")


if __name__ == "__main__":
    main()
