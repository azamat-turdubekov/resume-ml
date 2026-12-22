"""Прогон всех резюме из test-set и общая таблица.

    python run_all.py
    python run_all.py --model qwen3:8b

Рядом с каждым резюме лежит <имя>.expected.json с правильными ответами.
Если файл не должен разбираться, там текст ошибки: {"error": "..."}.
"""
import argparse
import json
import re
import statistics
from pathlib import Path

import extract

LANGS = {"ru": "русский", "kk": "казахский", "ky": "кыргызский"}
GROUPS = (("Имя, контакты, дата рождения", r"first_name|last_name|birth_date|country|city|phone|email"),
          ("Должность", r"title"), ("О себе", r"about"), ("Навыки", r"skills"), ("Языки и уровни", r"language|level"),
          ("Ссылки", r"portfolio_links"), ("Места работы: даты", r"работа \d+: (start|end|current)"),
          ("Места работы: компания и должность", r"работа \d+: (company|position)"),
          ("Места работы: обязанности", r"работа \d+: duties"), ("Прочее", r".*"))


def group(field):
    return next(name for name, pattern in GROUPS if re.match(pattern, field))


def percent(ok, total):
    return f"{ok} из {total} ({100 * ok / total:.0f}%)" if total else "нет"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dir", type=Path, default=Path("test-set"))
    p.add_argument("--model", default=extract.MODEL)
    p.add_argument("--threads", type=int)
    p.add_argument("--out", type=Path, default=Path("results"))
    a = p.parse_args()

    extract.wait_ready()
    files = sorted(x for x in a.dir.iterdir() if x.suffix.lower() in (".pdf", ".doc", ".docx"))
    reports, refused, failed, by_lang, by_group = [], [], [], {}, {}
    for n, f in enumerate(files, 1):
        print(f"[{n}/{len(files)}] {f.name}", flush=True)
        expected = f.with_name(f.stem + ".expected.json")
        try:
            r = extract.process(f, a.model, a.threads, expected, a.out)
        except (SystemExit, Exception) as e:
            wanted = json.loads(expected.read_text(encoding="utf-8")).get("error") if expected.exists() else None
            if wanted and str(e) == wanted:  # такой файл и не должен разбираться
                print(f"  Верно отклонён: {e}", flush=True)
                refused.append((f.name, wanted))
                continue
            print(f"  Не получилось: {e}", flush=True)
            failed.append((f.name, str(e).splitlines()[0] if str(e) else type(e).__name__))
            continue
        extract.show(r)
        reports.append(r)
        lang = LANGS.get(f.stem.split("-")[1], "другой")
        rows = extract.score(r["fields"], json.loads(expected.read_text(encoding="utf-8")))
        for box, key in ((by_lang, lambda _: lang), (by_group, group)):
            for field, good, *_ in rows:
                c = box.setdefault(key(field), [0, 0])
                c[0] += good
                c[1] += 1
    if not reports:
        raise SystemExit("Ни одно резюме не обработано.")

    ok, total = (sum(r["score"][k] for r in reports) for k in ("correct", "total"))
    med = {k: statistics.median(r["seconds"][k] for r in reports) for k in ("docling", "model")}
    lines = [f"# Проверка на {len(reports)} резюме", "", f"Модель: `{a.model}`", "",
             f"- Верно: {percent(ok, total)}",
             f"- Исправить руками в одном резюме (медиана): {statistics.median(len(r['score']['errors']) for r in reports):g}",
             f"- Выдумано или лишнее: {sum(r['score']['invented'] for r in reports)}",
             f"- Время на резюме (медиана): Docling {med['docling']:.1f} с, модель {med['model']:.1f} с", "",
             "| Резюме | Верно | Docling, с | Модель, с |", "|---|---|---|---|"]
    lines += [f"| {r['file']} | {r['score']['correct']} из {r['score']['total']} | {r['seconds']['docling']:.1f} | {r['seconds']['model']:.1f} |"
              for r in reports]
    for title, box in (("Язык", by_lang), ("Поля", by_group)):
        lines += ["", f"| {title} | Верно |", "|---|---|"] + [f"| {k} | {percent(*v)} |" for k, v in box.items()]
    lines += ["", "## Ошибки", ""]
    lines += [f"- {r['file']}, {e['field']}: получено `{e['got']}`, ожидалось `{e['expected']}`"
              for r in reports for e in r["score"]["errors"]] or ["Нет."]
    if refused:
        lines += ["", "## Верно отклонены", ""] + [f"- {f}: {e}" for f, e in refused]
    if failed:
        lines += ["", "## Не обработаны", ""] + [f"- {f}: {e}" for f, e in failed]
    path = a.out / ("summary." + re.sub(r"[^\w.-]", "_", a.model) + ".md")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines[4:8]) + f"\n\nОбщая таблица: {path}")


if __name__ == "__main__":
    main()
