#!/usr/bin/env bash
set -euo pipefail

# usage check
if [[ $# -lt 1 ]]; then
  echo "Использование: $0 <audio-file> [-d|-t]" >&2
  exit 2
fi

file="$1"
shift || true

# detect flag (must be 0 or 1 flag)
mode="full"
if [[ $# -gt 0 ]]; then
  case "$1" in
    -d) mode="diarize" ;;
    -t) mode="transcribe" ;;
    *) echo "Неизвестная опция: $1" >&2; exit 1 ;;
  esac
  if [[ $# -gt 1 ]]; then
    echo "Ошибка: флаги взаимоисключающие." >&2
    exit 1
  fi
fi

if [[ ! -f "$file" ]]; then
  echo "Файл не найден: $file" >&2
  exit 3
fi

filename=$(basename "$file")
filename_base="${filename%%.*}"
file_dir=$(dirname "$file")

cd /srv/openai-whisper-docker/
rm -rf audio-files/*
cp "$file" audio-files/

transcribe() {
  echo "Transcription..."
  docker compose run --rm whisper-gpu whisper "$filename" --model large --language Russian --device cuda --output_dir /app
}
postprocess_transcribe() {
  echo "Postprocess..."
  cp "audio-files/${filename_base}.txt" "$file_dir/output.txt"
  echo "Saved: $file_dir/output.txt"
}

prepare_diarize() {
  rm -rf /srv/Nemo/inout/*
  cp "audio-files/${filename_base}.json" /srv/Nemo/inout
  cp "$file" /srv/Nemo/inout
}

diarize() {
  echo "Diarization..."
  cd /srv/Nemo/
  docker compose run --rm app python3 main.py "inout/$filename" "inout/${filename_base}.json" 8
  cp "/srv/Nemo/inout/${filename_base}_tagged.json" /srv/scripts/nemo_parser/input
}

postprocess() {
  echo "Postprocess..."
  cd /srv/scripts/nemo_parser
  python parse.py "/srv/scripts/nemo_parser/input/${filename_base}_tagged.json" -o "$file_dir/output.txt"
  echo "Saved: $file_dir/output.txt"
}

case "$mode" in
  transcribe)
    transcribe
    postprocess_transcribe
    ;;
  diarize)
    transcribe
    prepare_diarize
    diarize
    postprocess
    ;;
  full)
    transcribe
    prepare_diarize
    diarize
    postprocess
    ;;
esac
