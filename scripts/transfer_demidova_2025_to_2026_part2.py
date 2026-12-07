#!/usr/bin/env python3
"""Перенос разборов Demidova 2025 v1–20 → 2026 v11–30 (задачи 21–26).

Гипотеза: Вариант_2026(N) ≈ Вариант_2025(N-10) для N∈[11,30].

Что делает:
  1) сравнивает тексты части 2;
  2) копирует разбор из 2025 (файл scripts/solutions_2025 или BookTaskSolution);
  3) правит пути картинок 2025→2026;
  4) пишет scripts/solutions_2026/vN_tM.md;
  5) опционально заливает в БД (ключ из 2026, либо выравнивает с 2025 при near-identical тексте).

Примеры:
  .venv/bin/python scripts/transfer_demidova_2025_to_2026_part2.py --report-only
  .venv/bin/python scripts/transfer_demidova_2025_to_2026_part2.py --write-files
  .venv/bin/python scripts/transfer_demidova_2025_to_2026_part2.py --write-files --import-db
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from database import (  # noqa: E402
    BookAuthor,
    BookTask,
    BookTaskSolution,
    SessionLocal,
)
from services.manual_book_solution import set_manual_book_solution  # noqa: E402

SOL25 = ROOT / "scripts" / "solutions_2025"
SOL26 = ROOT / "scripts" / "solutions_2026"
REPORT = ROOT / "backups" / "demidova_2026_v11_30_transfer_report.json"
SHIFT_REPORT = ROOT / "backups" / "demidova_2026_v11_30_vs_2025_shift_report.json"

# Явные правки ключей 2026 (физика / единицы). Не слепое выравнивание к 2025.
# Ключ: (variant_2026, task) -> answer
ANSWER_OVERRIDES_2026: dict[tuple[int, int], str] = {
    (11, 23): "2,5·10^6 рад/с",  # ω=qB/m; в БД 2026 была потеряна степень
    (21, 23): "0,28 кг",  # масса льда, не °C
    (21, 24): "301 К",  # температура T2, не кДж
    (23, 22): "210 г",  # масса, не °C
    (23, 23): "0,3 мкДж",  # энергия конденсатора (не 0,3 Дж)
    (23, 25): "1 м/с",  # относительная скорость, не сила
    (24, 22): "630 г",  # масса воды, не °C
    (24, 23): "32 нДж",  # =0,032 мкДж, не 0,032 Дж
    (25, 23): "0,5 кг",  # не 500 кг
    (25, 24): "(Q-Mg(3h/2+5(H-h)/2))/(5p0(H-h)/2) м²",  # S символически
    (25, 25): "59 мкДж",  # эквивалент 0,059 Дж — единый формат с 2025
    (29, 26): "250 кДж",  # при m=2 кг
}

# Пары, где 2026 ключ вернее 2025 (не трогать при --fix-answers)
KEEP_2026_ANSWERS: set[tuple[int, int]] = {
    (20, 23),  # скорость 1 м/с (в 2025 ошибочно м/с²)
    (28, 23),  # масса капли 4 мг (в 2025 ошибочно 4 Кл)
    (28, 24),  # 1,9·10^5 Па (в 2025 ошибочно кПа)
    (30, 24),  # алгебраически ≡ 2025, оставляем форму записи 2026
}


def normalize(text: str) -> str:
    t = text or ""
    t = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", t)
    t = t.replace("\\,", " ").replace("\\ ", " ")
    t = re.sub(r"\$\$([^$]+)\$\$", r" \1 ", t)
    t = re.sub(r"\$([^$]+)\$", r" \1 ", t)
    t = re.sub(r"\\\((.+?)\\\)", r" \1 ", t)
    t = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", t)
    t = re.sub(r"\\[a-zA-Z]+", " ", t)
    t = t.replace("{", " ").replace("}", " ")
    t = t.lower().replace("ё", "е")
    t = re.sub(r"[^0-9a-zа-я.,;=+\-*/%]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def norm_answer(s: str) -> str:
    s = (s or "").strip()
    s = s.replace("−", "-").replace("–", "-").replace("—", "-")
    s = s.replace("₀", "0").replace("²", "^2").replace("³", "^3")
    s = s.replace(" ", "").replace(",", ".")
    return s.lower()


def classify(text26: str, text25: str) -> tuple[str, float, float]:
    n26, n25 = normalize(text26), normalize(text25)
    if not n26 or not n25:
        return "missing", 0.0, 0.0
    ratio = SequenceMatcher(None, n26, n25).ratio()
    s26 = re.sub(r"\d+(?:[.,]\d+)?", "#", n26)
    s25 = re.sub(r"\d+(?:[.,]\d+)?", "#", n25)
    struct = SequenceMatcher(None, s26, s25).ratio()
    if ratio >= 0.97:
        return "identical", ratio, struct
    if ratio >= 0.85:
        return "near", ratio, struct
    if struct >= 0.90:
        return "same_template_diff_numbers", ratio, struct
    return "different", ratio, struct


def adapt_solution_text(text: str, *, v2025: int, v2026: int, task: int) -> str:
    out = text or ""
    # media paths
    out = out.replace("/media/books/demidova/2025/", "/media/books/demidova/2026/")
    out = out.replace(f"/demidova/2025/v{v2025}_", f"/demidova/2026/v{v2026}_")
    out = out.replace(f"demidova/2025/v{v2025}_", f"demidova/2026/v{v2026}_")
    # prose year/variant mentions
    out = re.sub(
        rf"(Демидов[аы].{{0,20}})2025",
        rf"\g<1>2026",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        rf"вариант\s*{v2025}\b",
        f"вариант {v2026}",
        out,
        flags=re.IGNORECASE,
    )
    return out.lstrip()


def load_2025_solution(session, *, variant: int, task: int) -> tuple[str, str]:
    """Return (text, source_tag)."""
    path = SOL25 / f"v{variant}_t{task}.md"
    if path.exists():
        return path.read_text(encoding="utf-8"), f"file:{path.name}"
    row = (
        session.query(BookTask)
        .filter(
            BookTask.book_author == BookAuthor.DEMIDOVA,
            BookTask.book_year == 2025,
            BookTask.variant_number == variant,
            BookTask.task_number == task,
        )
        .one_or_none()
    )
    if row is None:
        return "", "missing"
    sol = (
        session.query(BookTaskSolution)
        .filter(BookTaskSolution.book_task_id == row.id)
        .one_or_none()
    )
    if sol and (sol.solution_text or "").strip():
        return sol.solution_text.strip() + "\n", f"db:{sol.solution_source}"
    return "", "missing"


@dataclass
class TransferItem:
    v2026: int
    v2025: int
    task: int
    status: str
    ratio: float
    answer_2026: str
    answer_2025: str
    answer_action: str
    solution_source: str
    wrote_file: bool
    imported_db: bool
    note: str = ""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report-only", action="store_true")
    p.add_argument("--write-files", action="store_true")
    p.add_argument("--import-db", action="store_true", help="Записать разборы в БД 2026")
    p.add_argument(
        "--fix-answers",
        action="store_true",
        help="При near/identical тексте выровнять битый ключ 2026 к 2025",
    )
    p.add_argument("--variants", default="11-30")
    args = p.parse_args(argv)

    # parse variants
    variants: list[int] = []
    for part in args.variants.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            variants.extend(range(int(a), int(b) + 1))
        elif part:
            variants.append(int(part))
    variants = sorted(set(variants))

    db = SessionLocal()
    items: list[TransferItem] = []
    try:
        for v2026 in variants:
            v2025 = v2026 - 10
            if v2025 < 1:
                continue
            for task in range(21, 27):
                row26 = (
                    db.query(BookTask)
                    .filter(
                        BookTask.book_author == BookAuthor.DEMIDOVA,
                        BookTask.book_year == 2026,
                        BookTask.variant_number == v2026,
                        BookTask.task_number == task,
                    )
                    .one_or_none()
                )
                row25 = (
                    db.query(BookTask)
                    .filter(
                        BookTask.book_author == BookAuthor.DEMIDOVA,
                        BookTask.book_year == 2025,
                        BookTask.variant_number == v2025,
                        BookTask.task_number == task,
                    )
                    .one_or_none()
                )
                if row26 is None or row25 is None:
                    items.append(
                        TransferItem(
                            v2026,
                            v2025,
                            task,
                            "missing_task",
                            0.0,
                            "",
                            "",
                            "skip",
                            "missing",
                            False,
                            False,
                            "нет BookTask",
                        )
                    )
                    continue

                status, ratio, _struct = classify(
                    row26.content_html or "", row25.content_html or ""
                )
                sol_text, sol_src = load_2025_solution(db, variant=v2025, task=task)
                a26 = (row26.answer or "").strip()
                a25 = (row25.answer or "").strip()

                answer_action = "keep_2026"
                note = ""
                final_answer = a26
                key = (v2026, task)

                if key in ANSWER_OVERRIDES_2026:
                    final_answer = ANSWER_OVERRIDES_2026[key]
                    if norm_answer(a26) != norm_answer(final_answer):
                        answer_action = "override_verified"
                        note = f"ключ исправлен по физике: {a26!r} → {final_answer!r}"
                    else:
                        answer_action = "override_confirmed"
                elif key in KEEP_2026_ANSWERS:
                    answer_action = "keep_2026_preferred"
                    if norm_answer(a26) != norm_answer(a25):
                        note = f"оставлен ключ 2026 ({a26!r}); 2025={a25!r}"
                elif (
                    status in {"identical", "near"}
                    and a25
                    and norm_answer(a26) != norm_answer(a25)
                ):
                    if args.fix_answers:
                        # только мягкие форматы: не затирать осмысленный 2026 ответ
                        # слепым копированием длинных качественных ключей 21-го
                        if len(a25) < 80 and not a25.strip().startswith("="):
                            final_answer = a25
                            answer_action = "align_to_2025"
                            note = f"ключ выровнен к 2025 ({a26!r} → {a25!r})"
                        else:
                            answer_action = "review_answer_mismatch"
                            note = (
                                f"ключи расходятся (не авто-align): "
                                f"2026={a26!r} 2025={a25!r}"
                            )
                    else:
                        answer_action = "review_answer_mismatch"
                        note = (
                            f"ключи расходятся при похожем тексте: "
                            f"2026={a26!r} 2025={a25!r}"
                        )
                elif status == "same_template_diff_numbers":
                    answer_action = "keep_2026_recheck_numbers"
                    note = "шаблон похож, числа могут отличаться — проверьте пересчёт"
                elif status == "different":
                    answer_action = "keep_2026_manual_adapt"
                    note = "тексты существенно отличаются — нужна ручная адаптация"
                    # v30 t24: формулы эквивалентны
                    if v2026 == 30 and task == 24:
                        note = (
                            "формулировки близки; ответы алгебраически эквивалентны "
                            f"(2026={a26!r}, 2025={a25!r})"
                        )
                        answer_action = "keep_2026_equivalent"

                wrote = False
                imported = False
                adapted = ""
                if sol_text.strip():
                    adapted = adapt_solution_text(
                        sol_text, v2025=v2025, v2026=v2026, task=task
                    )
                    if args.write_files and not args.report_only:
                        SOL26.mkdir(parents=True, exist_ok=True)
                        out_path = SOL26 / f"v{v2026}_t{task}.md"
                        out_path.write_text(adapted, encoding="utf-8")
                        wrote = True
                    if args.import_db and not args.report_only:
                        need_answer = answer_action in {
                            "override_verified",
                            "align_to_2025",
                        }
                        explicit = final_answer if need_answer else None
                        set_manual_book_solution(
                            db,
                            variant=v2026,
                            task=task,
                            solution_text=adapted,
                            answer=explicit,
                            book_year=2026,
                            book_author=BookAuthor.DEMIDOVA,
                            sync_json=True,
                            sync_keys=bool(explicit),
                        )
                        imported = True
                else:
                    note = (note + "; " if note else "") + "нет исходного разбора 2025"

                items.append(
                    TransferItem(
                        v2026=v2026,
                        v2025=v2025,
                        task=task,
                        status=status,
                        ratio=round(ratio, 3),
                        answer_2026=a26,
                        answer_2025=a25,
                        answer_action=answer_action,
                        solution_source=sol_src,
                        wrote_file=wrote,
                        imported_db=imported,
                        note=note,
                    )
                )
    finally:
        db.close()

    summary = {
        "variants": variants,
        "total": len(items),
        "by_status": {},
        "wrote_files": sum(1 for i in items if i.wrote_file),
        "imported_db": sum(1 for i in items if i.imported_db),
        "missing_solutions": sum(1 for i in items if i.solution_source == "missing"),
        "answer_mismatches": sum(
            1 for i in items if i.answer_action.startswith("review")
        ),
    }
    for i in items:
        summary["by_status"][i.status] = summary["by_status"].get(i.status, 0) + 1

    payload = {"summary": summary, "items": [asdict(i) for i in items]}
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Console matrix
    print("SUMMARY", json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"\n{'v26←v25':<10}" + " ".join(f"{t:>8}" for t in range(21, 27)))
    for v2026 in variants:
        v2025 = v2026 - 10
        cells = []
        for task in range(21, 27):
            it = next(i for i in items if i.v2026 == v2026 and i.task == task)
            tag = {
                "identical": "OK",
                "near": "~",
                "same_template_diff_numbers": "NUM",
                "different": "DIFF",
                "missing_task": "MISS",
            }.get(it.status, "?")
            mark = "F" if it.wrote_file else ("." if it.solution_source != "missing" else "x")
            cells.append(f"{tag}{mark}")
        print(f"{v2026:>2}←{v2025:<2}     " + " ".join(f"{c:>8}" for c in cells))

    print("\nNotes (mismatches / diff / missing):")
    for it in items:
        if it.solution_source == "missing" or it.status in {
            "different",
            "same_template_diff_numbers",
        } or it.answer_action.startswith("review"):
            print(
                f"  v{it.v2026}←v{it.v2025} t{it.task}: {it.status} "
                f"src={it.solution_source} {it.note}"
            )
    print(f"\nReport: {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
