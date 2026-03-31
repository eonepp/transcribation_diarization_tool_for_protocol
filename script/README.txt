# Простой пример
./script.sh meeting_recording.wav -t

# С абсолютным путём
./script.sh /home/user/audio/conference.mp3 -t

# Результат:
# → создаст файл output.txt в той же папке, где лежит аудио

# Пример
./script.sh interview.wav -d

# Результат:
# → выполнит транскрибацию + диаризацию
# → создаст output.txt с разметкой по спикерам
# → файл будет выглядеть примерно так:
# [00:01-00:15] Спикер 1: Добрый день...
# [00:16-00:42] Спикер 2: Здравствуйте, давайте начнём...

# Обязательные аргументы: аудио + шаблон .docx + повестка .txt
./script.sh board_meeting.wav -p template.docx agenda.txt

# С путями к файлам
./script.sh /data/audio/2026-03-30.wav \
  -p \
  /data/templates/protocol_template.docx \
  /data/agendas/2026-03-30.txt

# Результат:
# → output.txt — размеченная транскрипция
# → filled_document.docx — итоговый протокол в формате Word