#!/bin/bash
# Среда «Монтаж» для облачного Claude Code: ffmpeg + распознавание речи
S=""; [ "$(id -u)" -ne 0 ] && S="sudo"
($S apt-get update -qq && $S env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ffmpeg >/dev/null) &
(pip install -q faster-whisper gdown "av<17" 2>/dev/null || pip install -q --break-system-packages faster-whisper gdown "av<17") &
wait
# Модель распознавания (~1,6 ГБ) — скачается один раз и сохранится в кэше среды
python3 -c "from faster_whisper import WhisperModel; WhisperModel('large-v3-turbo', device='cpu', compute_type='int8')" || true
echo "studio setup done"
