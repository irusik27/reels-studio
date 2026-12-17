"""Аналіз ролика-референсу (чужого ролика-зразка). У репозиторій НЕ потрапляє нічого з самого ролика.

Використання:
  python3 scripts/reference.py "<посилання або шлях>" "<назва>"   # скачати й проаналізувати
  python3 scripts/reference.py --clean "<назва>"                    # видалити все скачане

Результат (усе в raw/ref-<slug>/, не комітиться):
  analysis.json  — тривалість, текст мови з таймкодами, зміни кадрів, піки звуку, темп
  sheets/*.jpg   — листи кадрів кожні 0,5 с (24 кадри = 12 с на лист) з таймкодом
Далі Claude дивиться листи і пише references/<slug>.md (див. CLAUDE.md), потім запускає --clean.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import RAW, FONTS, slugify, probe
from prep import download

STEP = 0.5          # крок кадрів для листів, с
COLS, ROWS = 6, 4   # кадрів на листі
SR = 11025          # частота для аналізу звуку


def video_info(src):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "json", src],
                         capture_output=True, text=True, check=True).stdout
    st = json.loads(out)["streams"][0]
    n, d = st["r_frame_rate"].split("/")
    return st["width"], st["height"], round(float(n) / float(d or 1), 2)


def scenes(src, thresh):
    """Моменти різкої зміни кадру (ffmpeg scdet)."""
    meta = os.path.join(os.path.dirname(src), "scd.txt")
    subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vf",
                    f"scale=360:-2,scdet=threshold={thresh}:sc_pass=1,metadata=mode=print:file={meta}",
                    "-an", "-f", "null", "-"], check=True)
    out, score = [], None
    for line in open(meta, encoding="utf-8"):
        line = line.strip()
        if line.startswith("lavfi.scd.score="):
            score = float(line.split("=")[1])
        elif line.startswith("lavfi.scd.time="):
            out.append({"t": round(float(line.split("=")[1]), 2), "score": round(score or 0, 1)})
    return out


def sheets(src, d, dur):
    sd = os.path.join(d, "sheets")
    shutil.rmtree(sd, ignore_errors=True)
    os.makedirs(sd)
    font = os.path.join(FONTS, "Montserrat-ExtraBold.ttf")
    label = (f"drawtext=fontfile={font}:text='%{{eif\\:trunc(t)\\:d}}.%{{eif\\:mod(round(t*10)\\,10)\\:d}}с':"
             "x=6:y=6:fontsize=26:fontcolor=white:box=1:boxcolor=black@0.7:boxborderw=5")
    vf = (f"fps=1/{STEP},scale=240:-2:force_original_aspect_ratio=decrease,{label},"
          f"tile={COLS}x{ROWS}:padding=4:margin=4:color=0x222222")
    subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vf", vf, "-q:v", "4",
                    os.path.join(sd, "sheet_%02d.jpg")], check=True)
    per = COLS * ROWS * STEP
    files = sorted(os.listdir(sd))
    return [{"file": os.path.join(sd, f), "from": round(i * per, 1), "to": round(min(dur, (i + 1) * per), 1)}
            for i, f in enumerate(files)]


def audio_analysis(src, words):
    """Піки гучності (кандидати на звукові ефекти/акценти), рівень фону між фразами, приблизний темп."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.float32)
    if x.size < SR:
        return {}
    hop = 256
    n = x.size // hop
    rms = np.sqrt(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    ht = hop / SR
    # піки: різкий стрибок над локальним медіанним рівнем (вікно 1 с)
    win = int(1 / ht)
    peaks, last = [], -1.0
    for i in range(win, n - 1):
        base = np.median(db[i - win:i])
        if db[i] - base > 9 and db[i] > -35 and db[i] >= db[i + 1] and i * ht - last > 0.4:
            t = round(i * ht, 2)
            speech = any(w["s"] - 0.05 <= t <= w["e"] + 0.05 for w in words)
            peaks.append({"t": t, "jump_db": round(float(db[i] - base), 1), "during_speech": speech})
            last = i * ht
    # фон між словами (музика/тиша)
    mask = np.ones(n, dtype=bool)
    for w in words:
        mask[int(w["s"] / ht):int(w["e"] / ht) + 1] = False
    gap = db[mask]
    bg = round(float(np.median(gap)), 1) if gap.size > 20 else None
    # темп за автокореляцією огинаючої (60–180 уд/хв)
    env = np.maximum(0, np.diff(db))
    env = env - env.mean()
    ac = np.correlate(env, env, mode="full")[env.size - 1:]
    lo, hi = int(60 / 180 / ht), int(60 / 60 / ht)
    bpm = None
    if hi < ac.size:
        lag = lo + int(np.argmax(ac[lo:hi]))
        strength = float(ac[lag] / (ac[0] + 1e-9))
        if strength >= 0.3:  # слабка періодичність — темп не визначається
            bpm = {"bpm": round(60 / (lag * ht)), "confidence": round(strength, 2)}
    loud = round(float(np.percentile(db, 95)), 1)
    return {"peaks": peaks, "background_db": bg, "loud95_db": loud, "tempo": bpm,
            "note": "background_db між фразами > -40 дБ — найімовірніше, є музика/фон; < -50 — тиша"}


def transcribe(src, d):
    from faster_whisper import WhisperModel
    wav = os.path.join(d, "audio.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", src, "-vn", "-ac", "1", "-ar", "16000", wav], check=True)
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "large-v3-turbo"), device="cpu", compute_type="int8")
    segs, info = model.transcribe(wav, word_timestamps=True, vad_filter=True, beam_size=5)
    lines, words = [], []
    for s in segs:
        lines.append({"s": round(s.start, 2), "e": round(s.end, 2), "text": s.text.strip()})
        for w in s.words or []:
            if w.word.strip():
                words.append({"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)})
    return info.language, lines, words


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", nargs="?")
    ap.add_argument("name")
    ap.add_argument("--clean", action="store_true", help="видалити все скачане для цього референсу")
    ap.add_argument("--thresh", type=float, default=10, help="поріг scdet (менше — чутливіше)")
    a = ap.parse_args()
    slug = slugify(a.name)
    d = os.path.join(RAW, "ref-" + slug)
    if a.clean:
        shutil.rmtree(d, ignore_errors=True)
        print(f"ВИДАЛЕНО {d}")
        return
    if not a.source:
        sys.exit("Потрібне посилання на відео.")

    src = download(a.source, "ref-" + slug)
    dur, has_audio = probe(src)
    w, h, fps = video_info(src)
    lang, lines, words = transcribe(src, d) if has_audio else (None, [], [])
    sc = scenes(src, a.thresh)
    shots = [0.0] + [s["t"] for s in sc] + [dur]
    lens = [b - a_ for a_, b in zip(shots, shots[1:]) if b - a_ > 0.05]
    sh = sheets(src, d, dur)
    au = audio_analysis(src, words) if has_audio else {}

    res = {"name": a.name, "slug": slug, "duration": round(dur, 2), "size": f"{w}x{h}", "fps": fps,
           "language": lang, "speech": lines, "words": words,
           "scene_changes": sc, "shots": len(lens),
           "avg_shot_s": round(sum(lens) / len(lens), 2) if lens else None,
           "cuts_per_10s": round(len(sc) / dur * 10, 1) if dur else 0,
           "first_cut_s": sc[0]["t"] if sc else None,
           "audio": au, "sheets": sh}
    with open(os.path.join(d, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)

    # коротке зведення для Claude
    print(f"РЕФЕРЕНС {a.name} → references/{slug}.md")
    print(f"тривалість {dur:.1f} с · {w}x{h} · {fps} fps · мова: {lang}")
    print(f"змін кадру: {len(sc)} ({res['cuts_per_10s']} на 10 с), середній план {res['avg_shot_s']} с")
    print("зміни кадру:", ", ".join(f"{s['t']}" for s in sc) or "—")
    if au:
        tempo = au.get("tempo")
        print(f"фон між фразами: {au.get('background_db')} дБ · темп: "
              f"{str(tempo['bpm']) + ' уд/хв' if tempo else 'не визначено'}")
        print("піки звуку (можливі ефекти):",
              ", ".join(f"{p['t']}{'' if p['during_speech'] else '*'}" for p in au.get("peaks", [])) or "—",
              "(* — поза мовою)")
    print("мова:")
    for ln in lines:
        print(f"  {ln['s']:6.2f}–{ln['e']:6.2f}  {ln['text']}")
    print("листи кадрів:")
    for s in sh:
        print(f"  {s['file']}  ({s['from']}–{s['to']} с)")
    print(f"повний аналіз: {os.path.join(d, 'analysis.json')}")


if __name__ == "__main__":
    main()
