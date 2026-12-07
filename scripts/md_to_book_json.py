import json
import re
from pathlib import Path

def parse_md_variant(md_content: str, subject: str, author: str, year: int, variant_num: int):
    """
    Парсит Markdown вида:
    ## Задание 1
    Текст задачи с $LaTeX$...
    **Ответ:** 60
    """
    tasks = []
    # Регулярка под задачи
    pattern = r"##\s*Задание\s*№?(\d+)\n(.*?)(?=\n\*\*Ответ:\*\*|\Z)"
    answers_pattern = r"\*\*Ответ:\*\*\s*(.*)"
    
    # Разбиваем по блокам задач
    raw_tasks = re.split(r"(?=##\s*Задание)", md_content)
    
    for block in raw_tasks:
        if not block.strip():
            continue
        
        num_match = re.search(r"##\s*Задание\s*№?(\d+)", block)
        ans_match = re.search(r"\*\*Ответ:\*\*\s*(.*)", block)
        
        if num_match:
            task_num = int(num_match.group(1))
            # Извлекаем текст задачи между заголовком и ответом
            text = block[num_match.end():].split("**Ответ:**")[0].strip()
            answer = ans_match.group(1).strip() if ans_match else ""
            
            # Поиск картинок вида ![alt](path)
            images = re.findall(r"!\[.*?\]\((.*?)\)", text)
            
            tasks.append({
                "task_number": task_num,
                "text": text,
                "answer": answer,
                "images": images
            })

    return {
        "meta": {
            "subject": subject,
            "book_author": author,
            "book_year": year
        },
        "variants": [
            {
                "variant_number": variant_num,
                "tasks": tasks
            }
        ]
    }