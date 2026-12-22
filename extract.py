"""Резюме (PDF/DOCX) -> Docling -> модель в Ollama -> поля мастера AKRONTA.

    python extract.py test-resumes/resume-ru-two-columns.pdf --expected test-resumes/resume-ru.expected.json

Всё работает локально: Docling на порту 5001, Ollama на порту 11434.
Сторонние библиотеки не нужны.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

DOCLING = os.environ.get("DOCLING_URL", "http://127.0.0.1:5001")
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = "qwen3:4b-instruct-2507-q4_K_M"

PROMPT = """Ты переносишь данные из резюме в форму. Правила:
- Бери только то, что написано в резюме. Ничего не придумывай. Если данных нет, ставь null или пустой список.
- Не переводи и не исправляй текст: копируй на языке оригинала, сохраняя буквы ә ғ қ ң ө ұ ү һ і.
- Даты копируй как в резюме, например «март 2022» или «09.2019». Если человек работает там сейчас, в end скопируй эти слова.
- title: желаемая или текущая должность.
- country и city: где живёт человек. «Кыргызстан, Бишкек» значит country «Кыргызстан», city «Бишкек».
- skills: только раздел навыков, каждый навык отдельно.
- languages: только языки общения. В level скопируй уровень словами из резюме.
- experience: все места работы в порядке резюме. company: только название организации, без города.
- Образование в experience не включай."""
# Эти правила добавляются, только если код не нашёл текст сам и его должна переписать модель
ABOUT_RULE = "\n- about: текст раздела «О себе» целиком."
DUTIES_RULE = "\n- duties: каждая обязанность этого места работы отдельной строкой списка."

STR = {"type": ["string", "null"]}
LIST = {"type": "array", "items": {"type": "string"}}


def obj(**props):
    return {"type": "object", "properties": props, "required": list(props)}




def schema(skip=(), about=False, duties=False):
    """Поля, которые заполняет модель. Чем их меньше, тем быстрее ответ."""
    job = dict(position=STR, company=STR, start=STR, end=STR, **({"duties": LIST} if duties else {}))
    fields = dict(
        first_name=STR, last_name=STR, birth_date=STR, country=STR, city=STR, phone=STR, email=STR,
        title=STR, about=STR, skills=LIST,
        languages={"type": "array", "items": obj(language={"type": "string"}, level=STR)},
        portfolio_links=LIST,
        experience={"type": "array", "items": obj(**job)},
    )
    if not about:
        del fields["about"]
    return obj(**{k: v for k, v in fields.items() if k not in skip})


# Начала названий месяцев: русские, казахские, кыргызские
MONTHS = [
    ("янв", "jan", "қаңтар", "үчтүн"), ("фев", "feb", "ақпан", "бирдин"), ("мар", "mar", "наурыз", "жалган"),
    ("апр", "apr", "сәуір", "чын"), ("май", "мая", "мамыр", "may", "бугу"), ("июн", "jun", "маусым", "кулжа"),
    ("июл", "jul", "шілде", "теке"), ("авг", "aug", "тамыз", "баш оона"), ("сен", "sep", "қыркүйек", "аяк оона"),
    ("окт", "oct", "қазан", "тогуздун"), ("ноя", "nov", "қараша", "жетинин"), ("дек", "dec", "желтоқсан", "бештин"),
]
NOW = ("настоя", "сейчас", "н.в", "н. в", "present", "қазір", "азыр", "учур")


def post(url, body, content_type, timeout=900):
    req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"{url}: ошибка {e.code}\n{e.read().decode(errors='replace')[:500]}")
    except urllib.error.URLError as e:
        sys.exit(f"{url}: сервис не отвечает ({e.reason})")
    except ConnectionError as e:
        sys.exit(f"{url}: соединение оборвалось ({e})")


def fix_tessdata():
    """Docling в контейнере работает от другого пользователя. Если языковые файлы закрыты для чтения,
    Tesseract молча распознаёт сканы только английской моделью."""
    for f in (Path(__file__).parent / "tessdata").glob("*.traineddata"):
        if f.stat().st_mode & 0o004 == 0:
            f.chmod(0o644)
            print(f"Открыл для чтения языковой файл {f.name}: Docling не мог его прочитать", flush=True)


def wait_ready(limit=180):
    """Ждёт, пока Docling поднимется после запуска контейнера, и проверяет Ollama."""
    def alive(url):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.status == 200
        except OSError:
            return False

    fix_tessdata()
    start = time.monotonic()
    while not alive(f"{DOCLING}/ready"):
        if time.monotonic() - start > limit:
            sys.exit(f"Docling не ответил за {limit} с. Посмотрите: docker compose ps и docker compose logs --tail 50 docling")
        if time.monotonic() - start < 2:
            print("Жду, пока запустится Docling...", flush=True)
        time.sleep(2)
    if not alive(f"{OLLAMA}/api/version"):
        sys.exit(f"Ollama не отвечает по адресу {OLLAMA}. Запустите её: ollama serve")


def read_file(path):
    """Файл -> Markdown через Docling."""
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="to_formats"\r\n\r\nmd\r\n'
            # Распознавание сканов: Tesseract с русским, казахским, кыргызским и английским
            f'--{b}\r\nContent-Disposition: form-data; name="ocr_preset"\r\n\r\ntesseract\r\n'
            + "".join(f'--{b}\r\nContent-Disposition: form-data; name="ocr_lang"\r\n\r\n{x}\r\n' for x in ("iso:ru", "iso:kk", "iso:ky", "iso:en"))
            + f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="resume{path.suffix}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{b}--\r\n".encode()
    r = post(f"{DOCLING}/v1/convert/file", body, f"multipart/form-data; boundary={b}")
    md = (r.get("document") or {}).get("md_content")
    if not md:
        sys.exit(f"Docling не вернул текст: {r.get('status')} {r.get('errors')}")
    return md


def split_bullets(md):
    """Docling иногда оставляет пункты списка внутри строки: «03.2011 - 12.2017 · Начислял...»."""
    out = []
    for line in md.splitlines():
        if not line.startswith(("|", "#")):
            line = re.sub(r"\s+[·•▪●]\s+", "\n- ", line)
        out.append(line)
    return "\n".join(out)


def split_contacts(md):
    """Docling иногда склеивает контакты в одну строку. Ставим почту, телефон и дату на отдельные строки."""
    item = r"[\w.+-]+@[\w-]+\.[\w.-]+|\+\d[\d ()-]{8,}\d|\b\d{1,2}\.\d{1,2}\.\d{4}\b"
    out = []
    for line in md.splitlines():
        if len(found := re.findall(item, line)) > 1 and any(x[0] == "+" or "@" in x for x in found):
            line = re.sub(rf"\s*({item})\s*", r"\n\1\n", line)
            line = "\n".join(x.strip() for x in line.splitlines() if x.strip()).replace(":\n", ": ")
        out.append(line)
    return "\n".join(out)


ABOUT_HEAD = re.compile(r"^#+\s*(о себе|обо мне|мен туралы|өзім туралы|мен жөнүндө|өзүм жөнүндө|about( me)?|summary)\W*$", re.I)
DUTIES_HEAD = re.compile(r"обязанност|достижени|міндет|милдет", re.I)


def find_about(md):
    """Текст под заголовком «О себе» или None, если такого заголовка нет."""
    lines = md.splitlines()
    for i, line in enumerate(lines):
        if ABOUT_HEAD.match(line.strip()):
            body = []
            for x in lines[i + 1:]:
                if x.startswith("#"):
                    break
                body.append(x.strip())
            return "\n".join(x for x in body if x) or None
    return None


def norm(text):
    """Только буквы и цифры: кавычки, тире и двойные пробелы не мешают сравнению."""
    return " ".join(re.findall(r"\w+", (text or "").lower()))


def find_duties(md, jobs):
    """Обязанности каждого места работы: строки между его шапкой и следующей. None, если шапку найти не удалось.

    Шапку ищем по строке с датами: в ней есть год начала и год окончания (или «по настоящее время»),
    а рядом стоит название компании или должность.
    """
    lines = [x.strip() for x in md.splitlines() if x.strip()]
    plain = [norm(x) for x in lines]
    bullet = [bool(re.match(r"[-*•]\s", x)) for x in lines]
    heads, cursor = [], 0
    for job in jobs:
        years = [re.search(r"(?:19|20)\d\d", job[k] or "") for k in ("start", "end")]
        names = [n for n in (norm(job["company"]), norm(job["position"])) if n]
        if not years[0] or not names:
            return None
        for i in range(cursor, len(lines)):
            if bullet[i] or years[0][0] not in lines[i]:
                continue
            if not (years[1][0] in lines[i] if years[1] else any(n in lines[i].lower() for n in NOW)):
                continue
            near = [j for j in range(max(cursor, i - 3), min(len(lines), i + 3)) if not bullet[j]]
            head = [j for j in near if j == i or any(n in plain[j] and len(plain[j]) < len(n) + 60 for n in names)]
            if head == [i] and not any(n in plain[i] for n in names):
                continue
            heads.append((min(head), max(head)))
            cursor = max(head) + 1
            break
        else:
            return None
    result = []
    for n, (_, last) in enumerate(heads):
        stop = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        body = []
        for x in lines[last + 1:stop]:
            if DUTIES_HEAD.search(x) and (x.startswith("#") or x.endswith(":")):
                continue
            if x.startswith("#"):
                break
            body.append(re.sub(r"^(?:[-*•·¢“\".+]\s+)+", "", x))
        result.append(body)
    return result


def full_company(md, company, position):
    """Модель часто пишет «Берік Қала» вместо «Берік Қала» ЖШС. Берём название целиком из строки резюме."""
    name = norm(company)
    if not name:
        return company
    for line in md.splitlines():
        if re.match(r"\s*[-*•]\s", line) or name not in norm(line):
            continue
        # делим по запятым вне кавычек, вертикальным чертам и тире с пробелами
        for part in re.split(r",(?![^«]*»)|\||\s[–—-]\s", line):
            part = part.strip(" #*")
            extra = norm(part).replace(name, "", 1).split() if name in norm(part) else None
            if extra and len(extra) <= 3 and not re.search(r"\d", " ".join(extra)) \
                    and not (position and norm(position) in norm(part)):
                return part
    return company


def find_simple(md):
    """Поля, которые код находит надёжнее и быстрее модели."""
    found = {}
    if m := re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", md):
        found["email"] = m[0]
    if m := re.search(r"\+\d[\d ()-]{8,}\d", md):
        found["phone"] = m[0]
    if links := re.findall(r"https?://[^\s)>\]|]+", md):
        found["portfolio_links"] = list(dict.fromkeys(x.rstrip(".,;") for x in links))
    for line in md.splitlines():
        m = re.search(r"(?:рожд|туған|туулган|birth)\w*[^\d]*(.+)", line, re.I)
        if m and birth(m[1]):
            found["birth_date"] = m[1].strip()
            break
    return found


def partial_json(text):
    """Недописанный моделью JSON -> то, что в нём уже закончено."""
    stack, in_string, escaped, best = [], False, False, None
    for i, c in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
        elif c == '"':
            in_string = True
        elif c in "{[":
            stack.append("}" if c == "{" else "]")
        elif c in "}]":
            stack.pop()
            best = text[:i + 1] + "".join(reversed(stack))
        elif c == ",":
            best = text[:i] + "".join(reversed(stack))
    try:
        return json.loads(best) if best else {}
    except ValueError:
        return {}


def post_stream(url, body, on_text):
    """Ответ Ollama по частям: on_text получает весь текст, написанный к этому моменту."""
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    text = ""
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            for line in r:
                part = json.loads(line)
                if part.get("error"):
                    sys.exit(f"Ollama: {part['error']}")
                text += part.get("message", {}).get("content", "")
                if part.get("done"):
                    part["message"] = {"content": text}
                    return part
                on_text(text)
    except urllib.error.HTTPError as e:
        sys.exit(f"{url}: ошибка {e.code}\n{e.read().decode(errors='replace')[:500]}")
    except urllib.error.URLError as e:
        sys.exit(f"{url}: сервис не отвечает ({e.reason})")
    sys.exit("Ollama оборвала ответ.")


def ask_model(md, model, threads=None, skip=(), about=False, duties=False, on_partial=None):
    options = {"temperature": 0, "num_ctx": 8192, "num_predict": 4096}
    if threads:
        options["num_thread"] = threads
    prompt = PROMPT + (ABOUT_RULE if about else "") + (DUTIES_RULE if duties else "")
    body = json.dumps({
        "model": model, "stream": bool(on_partial), "think": False, "format": schema(skip, about, duties),
        "options": options,
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": "Резюме:\n\n" + md}],
    }).encode()
    if on_partial:
        r = post_stream(f"{OLLAMA}/api/chat", body, lambda t: on_partial(partial_json(t)))
    else:
        r = post(f"{OLLAMA}/api/chat", body, "application/json")
    if r.get("done_reason") == "length":
        sys.exit("Модель не уместила ответ в лимит, JSON обрезан.")
    return json.loads(r["message"]["content"]), r


def month(text):
    """«март 2022», «09.2019», «2019-09» -> YYYY-MM. Если месяца нет, вернёт None."""
    t = (text or "").lower()
    year = re.search(r"(?:19|20)\d\d", t)
    if not year:
        return None
    for i, names in enumerate(MONTHS, 1):
        if any(n in t for n in names):
            return f"{year[0]}-{i:02d}"
    m = re.search(r"\b(\d{1,2})[./](?:19|20)\d\d", t) or re.search(r"(?:19|20)\d\d[-./](\d{1,2})\b", t)
    return f"{year[0]}-{int(m[1]):02d}" if m and 1 <= int(m[1]) <= 12 else None


def birth(text):
    t = text or ""
    if m := re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", t):
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    if m := re.search(r"\d{4}-\d\d-\d\d", t):
        return m[0]
    ym, d = month(t), re.search(r"(?<!\d)(\d{1,2})(?!\d)", t)
    return f"{ym}-{int(d[1]):02d}" if ym and d else None


LEVELS = (("свободн", "C1"), ("еркін", "C1"), ("эркин", "C1"), ("fluent", "C1"), ("выше средн", "B2"),
          ("средн", "B1"), ("разговорн", "B1"), ("орта", "B1"), ("орто", "B1"), ("базов", "A2"), ("базалық", "A2"),
          ("начальн", "A1"), ("бастапқы", "A1"), ("баштапкы", "A1"), ("башталгыч", "A1"))


def level(text):
    t = (text or "").upper().translate(str.maketrans("АВС", "ABC"))
    if m := re.search(r"\b(A[0-2]|B[12]|C[12])\b", t):
        return m[1]
    t = (text or "").lower()
    return next((v for k, v in LEVELS if k in t), None)


def normalize(raw):
    out = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in raw.items()}
    out["birth_date"] = birth(raw["birth_date"])
    if raw["phone"]:
        out["phone"] = re.sub(r"[^\d+]", "", raw["phone"])
    out["title"] = (out["title"] or "")[:64] or None
    out["about"] = (out["about"] or "")[:3500] or None
    out["languages"] = [{"language": x["language"], "level": level(x["level"])} for x in raw["languages"]]
    out["experience"] = []
    for x in raw["experience"]:
        current = any(n in (x["end"] or "").lower() for n in NOW)
        out["experience"].append({
            "start": month(x["start"]), "end": None if current else month(x["end"]), "current": current,
            "company": x["company"], "position": x["position"], "duties": "\n".join(x["duties"])})
    out["no_experience"] = not out["experience"]
    return out


def same(a, b):
    def clean(v):
        return re.sub(r"[\s«»\"“”.,;—–-]+", " ", v).strip().lower() if isinstance(v, str) else v
    return clean(a) == clean(b)


def score(got, exp):
    """Список (поле, верно ли, получено, ожидалось)."""
    rows = [(k, same(got[k], exp[k]), got[k], exp[k]) for k in
            ("first_name", "last_name", "birth_date", "country", "city", "phone", "email", "title", "about", "no_experience")]
    for k in ("skills", "portfolio_links"):
        for e in exp[k]:
            hit = any(same(e, g) for g in got[k])
            rows.append((k, hit, e if hit else None, e))
        rows += [(k + " (лишнее)", False, g, None) for g in got[k] if not any(same(e, g) for e in exp[k])]
    for e in exp["languages"]:
        g = next((g for g in got["languages"] if same(g["language"], e["language"])), None)
        rows.append(("language", g is not None, g and g["language"], e["language"]))
        rows.append((f"level: {e['language']}", g is not None and g["level"] == e["level"], g and g["level"], e["level"]))
    rows += [("language (лишнее)", False, g["language"], None) for g in got["languages"]
             if not any(same(e["language"], g["language"]) for e in exp["languages"])]
    for i, e in enumerate(exp["experience"]):
        g = got["experience"][i] if i < len(got["experience"]) else {}
        rows += [(f"работа {i + 1}: {k}", k in g and same(g[k], e[k]), g.get(k), e[k])
                 for k in ("start", "end", "current", "company", "position", "duties")]
    rows += [("работа (лишнее)", False, g["company"], None) for g in got["experience"][len(exp["experience"]):]]
    return rows


def fill_gaps(raw):
    """Часть ответа -> полный набор полей. Незаконченные места работы и языки пропускаем."""
    full = {k: [] if k in ("skills", "languages", "portfolio_links", "experience") else None for k in schema(about=True)["properties"]}
    full.update(raw)
    full["languages"] = [x for x in full["languages"] if {"language", "level"} <= x.keys()]
    full["experience"] = [{"duties": [], **x} for x in full["experience"] if {"company", "position", "start", "end"} <= x.keys()]
    return full


def process(path, model=MODEL, threads=None, expected=None, out=Path("results"), notify=None):
    """Полный путь одного резюме. Возвращает отчёт и сохраняет его в out (None — ничего не сохранять).

    notify(raw) вызывается по ходу работы, когда готовы новые поля.
    """
    t0 = time.perf_counter()
    md = read_file(path)
    t1 = time.perf_counter()
    text = split_contacts(split_bullets(md))
    simple, about = find_simple(text), find_about(text)
    table = any(x.lstrip().startswith("|") for x in text.splitlines())
    on_partial = None
    if notify:
        ready = {**simple, "about": about}
        shown = [fill_gaps(ready)]
        notify(shown[0])

        def on_partial(part):
            now = fill_gaps({**part, **{k: v for k, v in ready.items() if v}})
            if now != shown[0]:
                shown[0] = now
                notify(now)
    raw, r = ask_model(text, model, threads, skip=simple, about=about is None, duties=table, on_partial=on_partial)
    raw.update(simple)
    raw.setdefault("about", about)
    retry, first = False, None
    if not table:
        duties = find_duties(text, raw["experience"])
        if duties is None:  # шапки мест работы не нашлись, обязанности перепишет модель
            retry = True
            first = raw["experience"]
            everything_else = set(schema()["properties"]) - {"experience"}
            full, r2 = ask_model(text, model, threads, skip=everything_else, duties=True)
            raw["experience"] = full["experience"]
            r = {k: r.get(k, 0) + r2.get(k, 0) for k in
                 ("load_duration", "prompt_eval_count", "prompt_eval_duration", "eval_count", "eval_duration")}
        else:
            for job, d in zip(raw["experience"], duties):
                job["duties"] = d
    for job in raw["experience"]:
        job["company"] = full_company(text, job["company"], job["position"])
    t2 = time.perf_counter()
    fields = normalize(raw)

    load = r.get("load_duration", 0) / 1e9
    report = {"file": path.name, "model": model, "threads": threads,
              "seconds": {"docling": round(t1 - t0, 2), "model": round(t2 - t1 - load, 2), "model_load": round(load, 2),
                          "read_prompt": round(r.get("prompt_eval_duration", 0) / 1e9, 2),
                          "write_answer": round(r.get("eval_duration", 0) / 1e9, 2)},
              "tokens": {"prompt": r.get("prompt_eval_count", 0), "answer": r.get("eval_count", 0)},
              "duties_by_model": table or retry, "model_retry": retry, "fields": fields, "raw": raw}
    if first:
        report["first_experience"] = first  # ответ, по которому не нашлись шапки
    if expected:
        rows = score(fields, json.loads(expected.read_text(encoding="utf-8")))
        report["score"] = {"correct": sum(x[1] for x in rows), "total": len(rows),
                           "invented": sum(1 for _, good, g, e in rows if not good and e is None),
                           "errors": [{"field": f, "got": g, "expected": e} for f, good, g, e in rows if not good]}
    if out is None:
        return report
    out.mkdir(exist_ok=True)
    name = path.stem + "." + re.sub(r"[^\w.-]", "_", model)
    (out / f"{name}.md").write_text(md, encoding="utf-8")
    (out / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def show(report):
    sec, tok = report["seconds"], report["tokens"]
    speed = tok["answer"] / sec["write_answer"] if sec["write_answer"] else 0
    print(f"  Docling {sec['docling']:.1f} с, модель {sec['model']:.1f} с "
          f"(чтение {sec['read_prompt']:.1f} с, ответ {sec['write_answer']:.1f} с: {tok['answer']} токенов, {speed:.1f} в секунду)")
    if "score" in report:
        print(f"  Верно {report['score']['correct']} из {report['score']['total']}")
        for e in report["score"]["errors"]:
            print(f"    - {e['field']}: получено {e['got']!r}, ожидалось {e['expected']!r}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file", type=Path)
    p.add_argument("--expected", type=Path, help="JSON с правильными ответами")
    p.add_argument("--model", default=MODEL)
    p.add_argument("--threads", type=int, help="сколько потоков процессора дать модели")
    p.add_argument("--out", type=Path, default=Path("results"))
    a = p.parse_args()
    wait_ready()
    print(a.file.name, flush=True)
    show(process(a.file, a.model, a.threads, a.expected, a.out))


if __name__ == "__main__":
    main()
