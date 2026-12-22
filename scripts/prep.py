"""Крок 1: скачати відео, розпізнати мову, вирізати паузи, зробити чернетку проєкту.

Використання:
  python3 scripts/prep.py "<посилання Google Drive або шлях>" <id> --title "Тема"
Результат: projects/<id>/project.json + projects/<id>/proxy.mp4 (для редактора).
Вихідник лежить у raw/<id>/ (не комітиться).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DEFAULT_THEME, RAW, COVER, MIX_ORDER, probe, concat_graph, save_project,
                    update_index, project_dir)

MED_PROMPT = ("Лікар фізичної та реабілітаційної медицини. Міофасціальний масаж, тейпування, "
              "кінезіотейп, мікроструми, лімфодренаж, сухий голковколювання, міостимуляція, "
              "пілінг, обгортання Arosha, фасції, триггерні точки, остеохондроз, протрузія, "
              "реабілітація, ST Clinic, Дніпро.")


def download(src, pid):
    d = os.path.join(RAW, pid)
    os.makedirs(d, exist_ok=True)
    for f in os.listdir(d):
        if f.startswith("src."):
            return os.path.join(d, f)
    if os.path.exists(src):
        ext = os.path.splitext(src)[1] or ".mp4"
        dst = os.path.join(d, "src" + ext)
        shutil.copy(src, dst)
        return dst
    dst = os.path.join(d, "src.mp4")
    if "drive.google" in src:
        r = subprocess.run(["gdown", "--fuzzy", src, "-O", dst])
    else:
        r = subprocess.run(["curl", "-L", "--fail", "-o", dst, src])
    if r.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) < 10000:
        sys.exit("НЕ_СКАЧАЛОСЬ: перевір, що доступ до файлу «Усі, хто має посилання».")
    return dst


def transcribe(path, pid, lang):
    cache = os.path.join(RAW, pid, "words.json")
    if os.path.exists(cache):
        return json.load(open(cache, encoding="utf-8"))
    from faster_whisper import WhisperModel
    wav = os.path.join(RAW, pid, "audio.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", wav], check=True)
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "large-v3-turbo"), device="cpu", compute_type="int8")
    segs, info = model.transcribe(wav, language=lang, word_timestamps=True, vad_filter=True,
                                  initial_prompt=MED_PROMPT, beam_size=5)
    words = []
    for s in segs:
        for w in s.words or []:
            t = w.word.strip()
            if t:
                words.append({"w": t, "s": round(w.start, 3), "e": round(w.end, 3), "p": round(w.probability, 2)})
    json.dump(words, open(cache, "w", encoding="utf-8"), ensure_ascii=False)
    return words


def make_segments(words, dur, pause, pad=0.15):
    if not words:
        return [[0.0, round(dur, 3)]]
    segs = []
    start = max(0.0, words[0]["s"] - pad)
    for a, b in zip(words, words[1:]):
        if b["s"] - a["e"] > pause:
            segs.append([start, a["e"] + pad])
            start = b["s"] - pad
    segs.append([start, min(dur, words[-1]["e"] + 0.3)])
    return [[round(s, 3), round(e, 3)] for s, e in segs if e - s > 0.1]


def to_proxy(segments, t):
    acc = 0.0
    for s, e in segments:
        if s - 0.2 <= t <= e + 0.2:
            return round(acc + min(max(t, s), e) - s, 3)
        acc += e - s
    return None


def make_phrases(words, duo=True):
    """duo=True — стиль «Два шрифти»: фрази по 2–5 слів (до 26 символів), рядки розкладаються автоматично."""
    max_w, max_c, gap = (5, 26, 0.45) if duo else (3, 16, 0.35)
    phrases, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        nxt = words[i + 1] if i + 1 < len(words) else None
        end = (nxt is None or len(cur) >= max_w or len(text) >= max_c or re.search(r"[.,!?:;…]$", w["w"])
               or (nxt["s"] - w["e"] > gap))
        # не залишати прийменник/сполучник у кінці фрази
        if end and nxt is not None and len(cur) < 4 and re.fullmatch(r"(?i)(і|й|та|в|у|з|із|зі|на|до|за|від|по|для|не|що|а|але|чи|як)", w["w"]):
            end = False
        if end:
            phrases.append(cur)
            cur = []
    out = []
    for i, ph in enumerate(phrases):
        ws = [{"w": x["w"], "s": x["s"], "e": x["e"]} for x in ph]
        long = [x for x in ws if len(re.sub(r"\W", "", x["w"])) >= 6]
        if len(ws) >= 2 and long and i % 2 == 0 and not duo:
            max(long, key=lambda x: len(x["w"]))["key"] = True
        out.append({"s": ws[0]["s"], "e": max(ws[-1]["e"], ws[0]["s"] + 0.4),
                    "style": "duo" if duo else MIX_ORDER[i % len(MIX_ORDER)], "words": ws})
    for a, b in zip(out, out[1:]):  # фраза висить до наступної, але не довше 0.6 с після останнього слова
        a["e"] = round(min(b["s"], a["e"] + 0.6), 3)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("id")
    ap.add_argument("--title", default="")
    ap.add_argument("--lang", default="uk")
    ap.add_argument("--pause", type=float, default=0.6, help="паузи довші за це (с) вирізаються")
    ap.add_argument("--keep-pauses", action="store_true", help="не вирізати паузи (для відео-процесу)")
    a = ap.parse_args()

    src = download(a.source, a.id)
    dur, has_audio = probe(src)
    words = transcribe(src, a.id, a.lang) if has_audio else []
    segments = [[0.0, round(dur, 3)]] if a.keep_pauses else make_segments(words, dur, a.pause)

    pw = []
    for w in words:
        s, e = to_proxy(segments, w["s"]), to_proxy(segments, w["e"])
        if s is not None and e is not None and e > s:
            pw.append({"w": w["w"], "s": s, "e": e})
    total = round(sum(e - s for s, e in segments), 3)

    d = project_dir(a.id)
    os.makedirs(d, exist_ok=True)
    graph = concat_graph(segments, has_audio, COVER + ",scale=720:1280", "aresample=48000")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "30", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", os.path.join(d, "proxy.mp4")], check=True)

    p = {"id": a.id, "title": a.title or a.id, "source": a.source if not os.path.exists(a.source) else "",
         "segments": segments, "duration": total, "video": "proxy.mp4", "style": "duo", "theme": DEFAULT_THEME,
         "phrases": make_phrases(pw), "cards": [], "zooms": [], "sounds": [], "cuts": [], "marks": [], "inserts": [],
         "version": 1}
    low = [w for w in words if w.get("p", 1) < 0.5]
    for w in low[:8]:
        t = to_proxy(segments, w["s"])
        if t is not None:
            p["marks"].append({"t": t, "note": f"перевірити слово «{w['w']}»"})
    save_project(p)
    update_index(p, "чернетка")
    print(json.dumps({"id": a.id, "duration": total, "words": len(pw), "phrases": len(p["phrases"]),
                      "cut_seconds": round(dur - total, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
