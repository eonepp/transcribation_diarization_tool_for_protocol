import os
import ollama
from ollama import Client
from datetime import datetime

client = Client(host='http://localhost:11434')

protocol = []

# ==================== SETTINGS ======================
INPUT_FILE = "transcript.txt"
TOPICS_FILE = "topics.txt"
OUTPUT_FILE = "final_protocol.txt"
OUTPUT_DIR = "chunks"

# Модель
# MODEL = "deepseek-r1:14b"
# MODEL = "deepseek-r1:32b"
# MODEL = "qwen2.5:14b"
# MODEL = "hf.co/Vikhrmodels/Vistral-24B-Instruct-GGUF:Q4_K_M"
# MODEL = "gemma2:27b"
MODEL = "gpt-oss:20b"

# КОНТЕКСТ
NUM_CTX = 48000

# Чанкинг (если текст больше NUM_CTX)
# Оставляем запас в 20% на промпт и ответ
CHUNK_SIZE = 100000
CHUNK_OVERLAP = 2000  # Перекрытие, чтобы не потерять контекст на стыках

# Температура: 0.3 лучше для поиска в длинном тексте, чем 0.1
TEMPERATURE = 0.1
TOP_P = 0.7

# ==================================================

os.makedirs(OUTPUT_DIR, exist_ok=True)

# Чтение тем
with open(TOPICS_FILE, "r", encoding="utf-8") as f:
    topics = f.read()
lines = [line.strip() for line in topics.splitlines() if line.strip()]

# Чтение транскрипта
with open(INPUT_FILE, "r", encoding="utf-8") as f:
    full_text = f.read()

# Функция разбивки текста на чанки
def chunk_text(text, chunk_size, overlap):
    chunks = []
    start = 0
    text_length = len(text)
    
    while start < text_length:
        end = start + chunk_size
        chunk = text[start:end]
        chunks.append(chunk)
        start += (chunk_size - overlap)
        
        if start >= text_length:
            break
    return chunks

# Подготовка чанков
text_chunks = chunk_text(full_text, CHUNK_SIZE, CHUNK_OVERLAP)
print(f"Текст разбит на {len(text_chunks)} частей(и).")

# Промпт (оптимизированный баланс между строгостью и поиском)
def get_prompt(topic, text_chunk):
    return f"""
EXPERT: Ты — AI-аналитик совещаний. Твоя задача — найти в стенограмме обсуждение заданных тем и извлекать факты.
Ты должен проявлять разумную инициативу в поиске смысловых соответствий, но не выдумывать факты.
# INPUT DATA
<TOPIC>
{topic}
</TOPIC>
<MEETING_TEXT>
{text_chunk}
</MEETING_TEXT>
# MATCHING CRITERIA (КРИТЕРИИ СОВПАДЕНИЯ)
Считай тему **НАЙДЕННОЙ**, если выполняется одно из условий:
1. **Прямое вхождение:** Название темы из <TOPIC> встречается в тексте.
2. **Синонимы и контекст:** В тексте обсуждается предмет темы другими словами (например, тема "Бюджет", в тексте "финансирование", "расходы", "смета").
3. **Действие:** По теме принимаются решения, назначаются ответственные или обсуждаются сроки.
Считай тему **НЕ НАЙДЕННОЙ**, только если:
1. Тема не упоминается вообще.
Выделяй жирым цветом или курсовом слова, если:
1. Упоминание есть, но это просто перечисление без обсуждения (нет контекста).
2. Обсуждение касается смежной области, но не раскрывает суть темы.
# TASK INSTRUCTIONS
1. Просканируй <MEETING_TEXT> на наличие совпадений по критериям выше.
2. Если тема найдена:
   - Сформулируй итог (1-2 предложения): что решили, какой статус, какая проблема.
   - Извлеки Исполнителя и Сроки.
3. Если тема не найдена:
   - В поле анализа строго: "Нет информации".
   - В полях исполнителя и сроков также пиши: "Нет информации".
# OUTPUT CONSTRAINTS
- Стиль: Сухой, официально-деловой, без воды.
- Запрещено: Вводить вступление, извинения, комментарии.
- Запрещено: Использовать внешние знания. Только текст внутри <MEETING_TEXT>.
- Формат вывода должен быть строго соблюдён.
# OUTPUT FORMAT
Анализ темы:
[Текст итога ИЛИ "Нет информации"]
Исполнитель:
[ФИО/Должность ИЛИ "Нет информации"]
Сроки:
[Дата/Период ИЛИ "Нет информации"]
"""

# Обработка каждой темы
for line in lines:
    print(f"\n--- Обработка темы: \"{line}\" ---")
    
    topic_results = []
    
    # Проход по всем чанкам для одной темы
    for i, chunk in enumerate(text_chunks):
        try:
            response = client.chat(
                model=MODEL,
                messages=[
                    {
                        'role': 'user',
                        'content': get_prompt(line, chunk),
                    }
                ],
                options={
                    "temperature": TEMPERATURE,
                    "top_p": TOP_P,
                    "num_ctx": NUM_CTX,
                    "num_gpu": 99,
                    "num_thread": 8
                },
                keep_alive=0
            )
            # --- Анализ заполненности ---

            # 1. Получаем данные из ответа
            input_tokens = response.get('prompt_eval_count', 0)
            output_tokens = response.get('eval_count', 0)
            total_tokens = input_tokens + output_tokens
            
            # 2. Считаем проценты
            # prompt_fill: насколько заполнен контекст входными данными
            prompt_fill_pct = (input_tokens / NUM_CTX) * 100
            # total_fill: насколько заполнен контекст с учетом ответа
            total_fill_pct = (total_tokens / NUM_CTX) * 100
            
            print(f"   Статистика контекста (лимит: {NUM_CTX}):")
            print(f"   Вход (prompt): {input_tokens} токенов ({prompt_fill_pct:.1f}%)")
            print(f"   Выход (answer): {output_tokens} токенов")
            print(f"   Всего: {total_tokens} токенов ({total_fill_pct:.1f}%)")
            
            # 3. Проверка на риск обрезки
            if input_tokens > NUM_CTX * 0.9:
                print("Внимание: Входной промпт занимает >90% контекста!")
                
            content = response["message"]["content"]
            topic_results.append(content)
            
        except Exception as e:
            print(f"Ошибка при обработке чанка {i}: {e}")
            continue
    
    # Агрегация результатов по чанкам
    # Если хотя бы в одном чанке найдена информация (не "Нет информации"), берем её
    final_analysis = "Нет информации"
    final_executor = "Нет информации"
    final_deadline = "Нет информации"
    
    for result in topic_results:
        # Парсинг ответа из чанка
        if "Анализ темы:" in result:
            analysis_part = result.split("Анализ темы:")[1].split("Исполнитель:")[0].strip()
            if analysis_part and analysis_part != "Нет информации":
                final_analysis = analysis_part
        
        if "Исполнитель:" in result:
            exec_part = result.split("Исполнитель:")[1].split("Сроки:")[0].strip()
            if exec_part and exec_part != "Нет информации":
                final_executor = exec_part
                
        if "Сроки:" in result:
            deadline_part = result.split("Сроки:")[1].strip()
            if deadline_part and deadline_part != "Нет информации":
                final_deadline = deadline_part
    
    # Формирование итогового блока
    protocol_entry = f"////{line}////\nАнализ темы:\n{final_analysis}\n\nИсполнитель:\n{final_executor}\n\nСроки:\n{final_deadline}\n\n\n"
    protocol.append(protocol_entry)

# Запись в файл
with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    for entry in protocol:
        f.write(entry)

print("\n=================== Готово ==================\n")
print(f"Протокол сохранен в {OUTPUT_FILE}")