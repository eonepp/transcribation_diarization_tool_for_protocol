#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Parser for agenda topics and protocol data to fill Word document template.

Project structure:
- template/
  -- document_template.docx  # IMPORTANT: must be .docx format (not .doc)
- output/
- input/
  -- topics.txt
  -- final_protocol.txt
- parse.py  

Requirements:
    pip install python-docx
"""

import os
import re
from pathlib import Path
from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.text import WD_PARAGRAPH_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement


def read_topics(filepath: str) -> list[str]:
    """Read topics from file, one per line, return as cleaned list."""
    with open(filepath, 'r', encoding='utf-8') as f:
        topics = [line.strip() for line in f if line.strip()]
    return topics

def clean_topic_name(raw_name: str) -> str:
    """Удаляет лишние слэши и пробелы из названия темы."""
    # Удаляем все слэши в начале и конце строки
    cleaned = raw_name.strip().strip('/')
    # Удаляем возможные оставшиеся слэши внутри (если формат ////Тема////)
    # Но обычно достаточно strip('/'), если слэши только по краям.
    # На всякий случай убираем повторяющиеся слэши, если они остались внутри по ошибке формата
    return cleaned

def parse_protocol(filepath: str) -> dict[str, dict]:
    """
    Исправленная версия парсера для формата ////Тема////.
    Теперь собирает поля: summary, executor, deadline, total, data
    (total и data берутся из блоков, если есть строки, начинающиеся с 'Итог:' или 'Дата:' соответственно;
    если таких строк нет — остаются пустыми).
    """
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()

    content = content.replace('\r\n', '\n')

    lines = content.split('\n')
    blocks = []
    current_block_lines = []
    is_inside_block = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith('//') and stripped.endswith('//'):
            if current_block_lines:
                blocks.append('\n'.join(current_block_lines))
                current_block_lines = []
            topic_name = stripped.strip('/')
            if topic_name:
                current_block_lines.append(topic_name)
                is_inside_block = True
        elif is_inside_block or current_block_lines:
            current_block_lines.append(line)

    if current_block_lines:
        blocks.append('\n'.join(current_block_lines))

    result = {}

    for block in blocks:
        block = block.strip()
        if not block:
            continue
        lines = block.split('\n')
        if not lines:
            continue
        topic_name = lines[0].strip()
        if not topic_name:
            continue

        data = {'summary': '', 'executor': '', 'deadline': '', 'total': '', 'data': ''}
        current_key = None

        for line in lines[1:]:
            line_stripped = line.strip()
            if not line_stripped:
                continue

            # section headers
            if line_stripped.startswith('Анализ темы:'):
                current_key = 'summary'
                remainder = line_stripped[len('Анализ темы:'):].strip()
                if remainder:
                    data[current_key] = remainder
            elif line_stripped.startswith('Исполнитель:'):
                current_key = 'executor'
                remainder = line_stripped[len('Исполнитель:'):].strip()
                if remainder:
                    data[current_key] = remainder
            elif line_stripped.startswith('Сроки:'):
                current_key = 'deadline'
                remainder = line_stripped[len('Сроки:'):].strip()
                if remainder:
                    data[current_key] = remainder
            # дополнительные возможные метки для total/data
            elif line_stripped.startswith('Итог:') or line_stripped.startswith('Total:'):
                current_key = 'total'
                remainder = re.split(r'Итог:|Total:', line_stripped, maxsplit=1)[1].strip()
                if remainder:
                    data[current_key] = remainder
            elif line_stripped.startswith('Дата:') or line_stripped.startswith('Data:'):
                current_key = 'data'
                remainder = re.split(r'Дата:|Data:', line_stripped, maxsplit=1)[1].strip()
                if remainder:
                    data[current_key] = remainder
            elif current_key:
                if data[current_key]:
                    data[current_key] += ' ' + line_stripped
                else:
                    data[current_key] = line_stripped

        print(f"[OK] Topic: '{topic_name}'")
        print(f"     Data: {data}")

        result[topic_name] = data

    return result


def _insert_paragraph_after(element, text, alignment=WD_PARAGRAPH_ALIGNMENT.LEFT, font_size_pt=11, bold_label=None):
    """
    Вставляет параграф после element. Если bold_label задан (строка),
    то в параграфе создаются два run: первый — bold_label (жирный), второй — остаток текста (не жирный).
    Возвращает созданный python-docx Paragraph.
    """
    p = OxmlElement('w:p')
    element.addnext(p)

    # Найти Paragraph объект
    paragraph = None
    for par in doc.paragraphs:
        if par._element is p:
            paragraph = par
            break
    if paragraph is None:
        # Создаём пустой параграф в документе и перемещаем его элемент
        paragraph = doc.add_paragraph()
        paragraph._element.getparent().remove(paragraph._element)
        element.getparent().insert(list(element.getparent()).index(element) + 1, paragraph._element)

    paragraph.alignment = alignment

    if bold_label:
        # Разделяем: label + rest
        rest = text[len(bold_label):].lstrip() if text.startswith(bold_label) else text
        run_label = paragraph.add_run(bold_label)
        run_label.bold = True
        run_label.font.size = Pt(font_size_pt)
        # добавляем пробел если нужно
        if rest:
            run_rest = paragraph.add_run(' ' + rest)
            run_rest.bold = False
            run_rest.font.size = Pt(font_size_pt)
    else:
        run = paragraph.add_run(text)
        run.bold = False
        run.font.size = Pt(font_size_pt)

    return paragraph

def create_invisible_table_row(doc, text_left, text_right):
    """Создает XML элемент таблицы с одной строкой и двумя ячейками без границ."""
    
    # Создаем элемент таблицы
    tbl = OxmlElement('w:tbl')
    
    # Свойства таблицы (автоширина)
    tblPr = OxmlElement('w:tblPr')
    tblWidth = OxmlElement('w:tblW')
    tblWidth.set(qn('w:w'), '0')
    tblWidth.set(qn('w:type'), 'auto')
    tblPr.append(tblWidth)
    
    # Убираем границы
    tblBorders = OxmlElement('w:tblBorders')
    for border in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        b = OxmlElement(f'w:{border}')
        b.set(qn('w:val'), 'nil')
        b.set(qn('w:sz'), '0')
        b.set(qn('w:space'), '0')
        b.set(qn('w:color'), 'auto')
        tblBorders.append(b)
    tblPr.append(tblBorders)
    tbl.append(tblPr)
    
    # Создаем строку
    tr = OxmlElement('w:tr')
    
    # Ячейка 1 (Лево - Анализ)
    tc1 = OxmlElement('w:tc')
    tcPr1 = OxmlElement('w:tcPr')
    # Ширина ячейки (можно задать процент, но оставим авто)
    tc1.append(tcPr1)
    p1 = OxmlElement('w:p')
    r1 = OxmlElement('w:r')
    t1 = OxmlElement('w:t')
    t1.text = text_left
    r1.append(t1)
    p1.append(r1)
    # Выравнивание по ширине
    pPr1 = OxmlElement('w:pPr')
    jc1 = OxmlElement('w:jc')
    jc1.set(qn('w:val'), 'both') # Justify
    pPr1.append(jc1)
    p1.insert(0, pPr1)
    
    tc1.append(p1)
    tr.append(tc1)
    
    # Ячейка 2 (Право - Исполнитель)
    tc2 = OxmlElement('w:tc')
    tcPr2 = OxmlElement('w:tcPr')
    tc2.append(tcPr2)
    p2 = OxmlElement('w:p')
    r2 = OxmlElement('w:r')
    t2 = OxmlElement('w:t')
    t2.text = text_right
    r2.append(t2)
    p2.append(r2)
    # Выравнивание по правому краю
    pPr2 = OxmlElement('w:pPr')
    jc2 = OxmlElement('w:jc')
    jc2.set(qn('w:val'), 'right')
    pPr2.append(jc2)
    p2.insert(0, pPr2)
    
    tc2.append(p2)
    tr.append(tc2)
    
    tbl.append(tr)
    return tbl

def fill_template(template_path: str, output_path: str, 
                  topics: list[str], protocol_data: dict[str, dict]) -> None:
    global doc  # используется в _insert_paragraph_after
    doc = Document(template_path)

    for paragraph in list(doc.paragraphs):
        text = paragraph.text

        if '{{ summary }}' in text:
            prefix, _, suffix = text.partition('{{ summary }}')
            paragraph.text = prefix
            current_element = paragraph._element

            for i, topic in enumerate(topics, 1):
                data = protocol_data.get(topic, {'summary': '', 'executor': '', 'deadline': ''})

                # 1) summary — justified, префикс номера
                summary_text = f"{i}. {data.get('summary', '')}".strip()
                p_summary = _insert_paragraph_after(current_element, summary_text, alignment=WD_PARAGRAPH_ALIGNMENT.JUSTIFY)
                if p_summary:
                    current_element = p_summary._element
                else:
                    # если не получилось найти параграф через return, просто ставим current_element на последний вставленный
                    current_element = current_element.getnext()

                # 2) Исполнитель: — справа, с жирным лейблом
                executor_label = "Исполнитель:"
                executor_text_full = f"{executor_label} {data.get('executor', '')}".strip()
                p_executor = _insert_paragraph_after(current_element, executor_text_full, alignment=WD_PARAGRAPH_ALIGNMENT.RIGHT, bold_label=executor_label)
                if p_executor:
                    current_element = p_executor._element
                else:
                    current_element = current_element.getnext()

                # 3) Сроки: — справа, с жирным лейблом
                deadline_label = "Сроки:"
                deadline_text_full = f"{deadline_label} {data.get('deadline', '')}".strip()
                p_deadline = _insert_paragraph_after(current_element, deadline_text_full, alignment=WD_PARAGRAPH_ALIGNMENT.RIGHT, bold_label=deadline_label)
                if p_deadline:
                    current_element = p_deadline._element
                else:
                    current_element = current_element.getnext()

            # вставка суффикса, если есть
            if suffix:
                p_suffix = _insert_paragraph_after(current_element, suffix, alignment=WD_PARAGRAPH_ALIGNMENT.LEFT)
                if p_suffix:
                    current_element = p_suffix._element

            # удалить исходный пустой параграф, если он пуст
            if not paragraph.text.strip():
                p_element = paragraph._element
                parent = p_element.getparent()
                parent.remove(p_element)

        elif '{{ topics }}' in text:
            topics_formatted = '\n'.join(f"{i+1}. {topic}" for i, topic in enumerate(topics))
            paragraph.text = text.replace('{{ topics }}', topics_formatted)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    doc.save(output_path)

def main():
    # Define paths relative to script location
    base_dir = Path(__file__).parent
    input_dir = base_dir / 'input'
    output_dir = base_dir / 'output'
    template_dir = base_dir / 'template'
    
    topics_file = input_dir / 'topics.txt'
    protocol_file = input_dir / 'final_protocol.txt'
    template_file = template_dir / 'document_template.docx'  # Must be .docx!
    output_file = output_dir / 'filled_document.docx'
    
    # Validate input files exist
    for file_path in [topics_file, protocol_file, template_file]:
        if not file_path.exists():
            raise FileNotFoundError(f"Required file not found: {file_path}")
    
    # Read and parse input files
    print("Reading topics...")
    topics = read_topics(topics_file)
    print(f"Found {len(topics)} topics")
    
    print("Parsing protocol...")
    protocol_data = parse_protocol(protocol_file)
    print(f"Found {len(protocol_data)} protocol entries")
    
    # Fill template
    print("Filling template...")
    fill_template(str(template_file), str(output_file), topics, protocol_data)
    
    print(f"✓ Document successfully created: {output_file}")


if __name__ == '__main__':
    main()