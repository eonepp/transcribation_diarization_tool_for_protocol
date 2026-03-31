#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# КОНФИГУРАЦИЯ ПУТЕЙ
# ==============================================================================
# Базовые директории сервисов (на хосте)
WHISPER_DIR="/srv/openai-whisper-docker"
NEMO_DIR="/srv/Nemo"
PARSER_DIR="/srv/scripts/nemo_parser"
LLM_DIR="/srv/scripts/llm_summary"

# ==============================================================================
# ПРОВЕРКА АРГУМЕНТОВ
# ==============================================================================

usage() {
  echo "Использование: $0 <audio-file> [опции]" >&2
  echo "Опции:" >&2
  echo "  -t          Только транскрибация" >&2
  echo "  -d          Диаризация (включает транскрибацию)" >&2
  echo "  -p          Протокол (транскрибация + диаризация + LLM + DOCX)" >&2
  echo "              Для -p требуются доп. аргументы: <шаблон.docx> <повестка.txt>" >&2
  echo "  (без флага) Полный цикл (транскрибация + диаризация)" >&2
  exit 1
}

if [[ $# -lt 1 ]]; then
  usage
fi

file="$1"
shift

# Режим по умолчанию
mode="full"
template_file=""
agenda_file=""

# Парсинг флага режима
if [[ $# -gt 0 ]]; then
  case "$1" in
    -t) mode="transcribe" ;;
    -d) mode="diarize" ;;
    -p) 
      mode="protocol"
      # Для режима протокола нужно еще 2 аргумента
      if [[ $# -lt 3 ]]; then
        echo "Ошибка: для режима -p необходимо указать шаблон (.docx) и повестку (.txt)" >&2
        echo "Пример: $0 audio.wav -p template.docx agenda.txt" >&2
        exit 1
      fi
      template_file="$2"
      agenda_file="$3"
      shift 2 # Сдвигаем еще на 2 аргумента
      ;;
    *) 
      echo "Неизвестная опция: $1" >&2
      usage
      ;;
  esac
  shift # Сдвигаем флаг режима
fi

# Если остались лишние аргументы
if [[ $# -gt 0 ]]; then
  echo "Ошибка: слишком много аргументов." >&2
  usage
fi

# Проверка существования входных файлов
if [[ ! -f "$file" ]]; then
  echo "Файл не найден: $file" >&2
  exit 1
fi

if [[ "$mode" == "protocol" ]]; then
  if [[ ! -f "$template_file" ]]; then
    echo "Файл шаблона не найден: $template_file" >&2
    exit 1
  fi
  if [[ ! -f "$agenda_file" ]]; then
    echo "Файл повестки не найден: $agenda_file" >&2
    exit 1
  fi
fi

# Подготовка переменных путей
filename=$(basename "$file")
filename_base="${filename%%.*}"
file_dir=$(dirname "$(realpath "$file")") # Абсолютный путь к директории файла

echo "Запуск обработки: $filename"
echo "Режим: $mode"
echo "Результаты будут сохранены в: $file_dir"

# ==============================================================================
# ФУНКЦИИ
# ==============================================================================

transcribe() {
  echo ">> Этап: Транскрибация..."
  cd "$WHISPER_DIR"
  
  # Очистка папки входа (осторожно, если используется несколькими пользователями)
  rm -rf audio-files/*
  cp "$file" audio-files/

  docker compose run --rm whisper-gpu whisper "$filename" \
    --model large \
    --language Russian \
    --device cuda \
    --output_dir /app
  
  # Whisper создаст файл .txt в /app (который смонтирован как audio-files или корень)
  # В исходном скрипте предполагалось, что .txt появится в audio-files или корне.
  # Исправляем путь копирования, исходя из логики postprocess_transcribe
  if [[ -f "audio-files/${filename_base}.txt" ]]; then
      : # Файл уже там, куда копируем
  elif [[ -f "${filename_base}.txt" ]]; then
      mv "${filename_base}.txt" audio-files/
  fi
}

postprocess_transcribe() {
  echo ">> Сохранение транскрипции..."
  # Копируем результат в директорию исходного файла
  cp "${WHISPER_DIR}/audio-files/${filename_base}.txt" "$file_dir/output.txt"
  echo "Сохранено: $file_dir/output.txt"
}

prepare_diarize() {
  echo ">> Подготовка к диаризации..."
  # Очищаем inout Nemo
  rm -rf "${NEMO_DIR}/inout"/*
  
  # Копируем JSON от Whisper и оригинальное аудио в Nemo
  cp "${WHISPER_DIR}/audio-files/${filename_base}.json" "${NEMO_DIR}/inout/"
  cp "$file" "${NEMO_DIR}/inout/"
}

diarize() {
  echo ">> Этап: Диаризация..."
  cd "$NEMO_DIR"
  
  # Запуск контейнера диаризации
  # Аргументы: аудио, json разметка, количество спикеров (8)
  docker compose run --rm app python3 main.py "inout/$filename" "inout/${filename_base}.json" 8
  
  # Результат помеченного JSON копируем в папку парсера
  cp "${NEMO_DIR}/inout/${filename_base}_tagged.json" "${PARSER_DIR}/input/"
}

postprocess_diarize() {
  echo ">> Сохранение диаризации..."
  cd "$PARSER_DIR"
  python parse.py "${PARSER_DIR}/input/${filename_base}_tagged.json" -o "$file_dir/output.txt"
  echo "Сохранено: $file_dir/output.txt"
}

run_protocol() {
  echo ">> Этап: Протоколирование (LLM + Заполнение DOCX)..."
  
  # 1. Подготовка для LLM
  cd "$LLM_DIR"
  cp "$file_dir/output.txt" "${LLM_DIR}/transcript.txt"
  cp "$agenda_file" "${LLM_DIR}/topics.txt" # Копируем повестку из аргумента
  
  echo "Запуск LLM суммаризации..."
  python main.py
  
  # 2. Подготовка для заполнителя DOCX (Nemo Parser)
  cd "$NEMO_DIR"
  
  # Копируем результат LLM во входные данные парсера
  cp "${LLM_DIR}/final_protocol.txt" "${NEMO_DIR}/parser/input/"
  
  # Копируем шаблон из аргумента в папку шаблонов парсера
  # Предполагаем, что парсер ищет шаблон как template.docx или берет из input
  # Исходя из комментария в исходном коде:
  cp "$template_file" "${NEMO_DIR}/parser/template/template.docx" 
  
  echo "Запуск генерации DOCX..."
  docker compose run --rm app python3 /app/parser/parse.py
  
  # 3. Забираем результат
  cp "${NEMO_DIR}/parser/input/output/filled_document.docx" "$file_dir/"
  
  echo "Сохранено: $file_dir/filled_document.docx"
}

# ==============================================================================
# ОСНОВНАЯ ЛОГИКА
# ==============================================================================

case "$mode" in
  transcribe)
    transcribe
    postprocess_transcribe
    ;;
  diarize)
    # Диаризация в этом пайплайне требует транскрипции (JSON от Whisper)
    transcribe
    prepare_diarize
    diarize
    postprocess_diarize
    ;;
  protocol)
    # Протокол требует полного цикла + LLM
    transcribe
    prepare_diarize
    diarize
    postprocess_diarize
    run_protocol
    ;;
  full)
    # Полный цикл без LLM/DOCX (транскрибация + диаризация)
    transcribe
    prepare_diarize
    diarize
    postprocess_diarize
    ;;
esac

echo "Готово."