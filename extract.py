"""Резюме (PDF/DOC/DOCX) -> Docling -> модель в Ollama -> поля мастера AKRONTA.

    python extract.py test-resumes/resume-ru-two-columns.pdf --expected test-resumes/resume-ru.expected.json

Всё работает локально: Docling на порту 5001, Ollama на порту 11434.
Сторонние библиотеки не нужны. Для старого формата .doc нужен LibreOffice.
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import tech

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
# А эти, если код нашёл несколько вариантов и не может выбрать
DOUBT_RULES = {
    "email": "\n- email: почта самого человека, а не рекомендателя, родственника или работодателя.",
    "phone": "\n- phone: телефон самого человека, а не рекомендателя, родственника или работодателя.",
    "birth_date": "\n- birth_date: дата рождения самого человека, а не детей или супругов.",
    "skills": "\n- skills: раздела навыков в резюме нет. Выпиши из текста программы, технологии и инструменты: только названия, без слов «знание» и «опыт».",
    "portfolio_links": "\n- portfolio_links: сайты с работами самого человека и его профили. Сайты работодателей не включай.",
}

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
NOW = ("наст", "сейчас", "н.в", "н. в", "present", "қазір", "азыр", "учур")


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


def old_word(data):
    """Старый Word (.doc) -> содержимое DOCX. Docling такой формат не открывает, поэтому сначала его читает LibreOffice."""
    if data.startswith(b"PK"):
        return data  # внутри обычный DOCX, просто с другим расширением
    if not data.startswith((b"\xd0\xcf\x11\xe0", b"{\\rtf")):  # сайты вакансий отдают под именем .doc и RTF
        sys.exit("Файл .doc повреждён или это не документ Word.")
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if not office:
        sys.exit("Для файлов .doc нужен LibreOffice. Установите его или сохраните резюме как DOCX.")
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "resume.doc").write_bytes(data)
        # Адрес прокси никуда не ведёт: если в документе есть ссылка на внешнюю картинку, LibreOffice её не загрузит
        env = {**os.environ, "HOME": str(folder), **dict.fromkeys(("http_proxy", "https_proxy"), "http://127.0.0.1:9")}
        try:
            subprocess.run([office, f"-env:UserInstallation={(folder / 'profile').as_uri()}", "--headless",
                            f"--infilter={'Rich Text Format' if data[:1] == b'{' else 'MS Word 97'}", "--convert-to", "docx",
                            "--outdir", str(folder), str(folder / "resume.doc")], env=env, capture_output=True, timeout=90)
        except subprocess.TimeoutExpired:
            sys.exit("LibreOffice не открыл файл .doc за 90 с. Сохраните резюме как DOCX.")
        result = folder / "resume.docx"
        if not result.exists():
            sys.exit("Не получилось открыть файл .doc. Возможно, он защищён паролем. Сохраните резюме как DOCX.")
        return result.read_bytes()


def read_file(path):
    """Файл -> Markdown через Docling."""
    data, suffix = path.read_bytes(), path.suffix.lower()
    if suffix == ".doc":
        data, suffix = old_word(data), ".docx"
    b = uuid.uuid4().hex
    body = (f'--{b}\r\nContent-Disposition: form-data; name="to_formats"\r\n\r\nmd\r\n'
            # Распознавание сканов: Tesseract с русским, казахским, кыргызским и английским
            f'--{b}\r\nContent-Disposition: form-data; name="ocr_preset"\r\n\r\ntesseract\r\n'
            + "".join(f'--{b}\r\nContent-Disposition: form-data; name="ocr_lang"\r\n\r\n{x}\r\n' for x in ("iso:ru", "iso:kk", "iso:ky", "iso:en"))
            + f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="resume{suffix}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{b}--\r\n".encode()
    r = post(f"{DOCLING}/v1/convert/file", body, f"multipart/form-data; boundary={b}")
    md = (r.get("document") or {}).get("md_content")
    if not md:
        sys.exit(f"Docling не вернул текст: {r.get('status')} {r.get('errors')}")
    return md


# Ссылки, которые сайт вакансий вставляет сам: поиск по компании или вузу, адрес самого резюме
SITE_LINK = r"https?://(?:(?:[\w-]+\.)*(?:superjob|hh|headhunter|rabota|zarplata|jooble|indeed)\.\w+(?=[/?)\s]|$)|[^\s)]*(?:/search|[?&](?:keywords?|query|search)))[^\s)]*"


def tidy(md):
    """Убирает следы разметки: «&amp;», «\\_», служебные ссылки сайта вакансий, подпись сайта с образцами,
    жирные подписи полей («**Организация:** Газпром») и перенос строки внутри периода работы."""
    md = re.sub(r"\\([_*#])", r"\1", html.unescape(md)).replace("\xa0", " ")
    md = re.sub(r"^\*\*([^*:\n]{2,60}):\s*\*\*[ \t]*", r"\1: ", md, flags=re.M)
    md = re.sub(r"^\W*(?:пример|образец|шаблон) резюме\b.*https?://.*$", "", md, flags=re.I | re.M)
    md = re.sub(rf"\[([^\]]*)\]\({SITE_LINK}\)", r"\1", md)
    md = re.sub(SITE_LINK, "", md)
    return re.sub(r"((?:19|20)\d\d)\s*([-–—])\s*\n\s*(?=(?:[^\W\d]+\.?\s+|\d\d[./])?(?:19|20)\d\d|(?:по )?наст|сейчас|present)", r"\1 \2 ", md, flags=re.I)


def split_bullets(md):
    """Docling иногда оставляет пункты списка внутри строки: «03.2011 - 12.2017 · Начислял...», склеивает соседние
    места работы, а сам значок списка читает как лишнюю букву: «Проверял сметы. е»."""
    junk = r"(?:[®©¢°*\"“”„]|[eе])"
    out = []
    for line in md.splitlines():
        if not line.startswith(("|", "#")):
            line = re.sub(rf"(?<=[.!?;])(?:\s+{junk})+$", "", line)
            line = re.sub(rf"^(\s*[-*•]\s+)(?:{junk}\s+)+(?=[^\W\d_])", r"\1", line)
            line = re.sub(r"\s+[·•▪●]\s+", "\n- ", line)
            line = re.sub(r"(?<=;)\s+[-–—]\s+", "\n- ", line)
            line = re.sub(r"(?<=[.!?])\s+(?=(?:\d\d[./])?(?:19|20)\d\d\s*[-–—]\s*(?:(?:\d\d[./])?(?:19|20)\d\d|наст|сейчас|present))", "\n", line)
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


ABOUT_HEAD = re.compile(r"((коротко |кратко |немного )?(о себе|обо мне)|кто я|профиль|мен туралы|өзім туралы|мен жөнүндө|өзүм жөнүндө|about( me)?|profile|summary)", re.I)
WORK_HEAD = re.compile(r"(опыт( работы)?|места работы|где работал\w*|трудов\w+ \w+|(еңбек|жұмыс) (тәжірибесі|өтілі)|(эмгек|иш) тажрыйбасы|(work |professional )?experience|employment( history)?)", re.I)
OTHER_HEAD = re.compile(
    r"((ключевые |профессиональные |технические )?навыки|умения|что умею|образование|курсы|сертификаты|(знание |иностранные )?языки?|контакты"
    r"|контактная информация|личные данные|рекомендации|портфолио|ссылки|проекты|хобби|интересы|увлечения|дополнительн\w+( \w+)?"
    r"|(кәсіби )?дағдылар(ы|ым)?|білімі?|тілдер|байланыс|ұсыныстар|(кесиптик )?көндүмдөр(ү|үм)?|билими?|тилдер|байланыш|сунуштар"
    r"|(key |technical )?skills|education|languages|contacts?|references|portfolio|links|projects|hobbies|interests)", re.I)
QUALITIES_HEAD = re.compile(r"(мои )?(личные|личностные) качества", re.I)
DUTIES_HEAD = re.compile(r"обязанност|достижени|міндет|милдет", re.I)


def is_vacancy(md):
    """Вакансия вместо резюме: есть и раздел «Требования», и раздел «Условия»."""
    heads = {re.sub(r"^[\W_]+|[\W_]+$", "", x).lower() for x in md.splitlines() if x.startswith("#") or x.rstrip(" *").endswith(":")}
    return bool(heads & {"требования", "мы ожидаем", "требования к кандидату"}) and bool(heads & {"условия", "мы предлагаем", "условия работы", "что мы предлагаем"})


def heading(line):
    """Текст заголовка или None. Заголовок бывает и без стиля: просто жирная строка или «НАВЫКИ» на отдельной строке."""
    line = line.strip()
    plain = re.sub(r"^[\W_]+|[\W_]+$", "", line)
    known = any(x.fullmatch(plain) for x in (ABOUT_HEAD, QUALITIES_HEAD, WORK_HEAD, OTHER_HEAD))
    return plain if line.startswith("#") or (known and not re.match(r"[-*•]\s|\|", line)) else None


def find_about(md):
    """Текст под заголовком «О себе», а если его нет, под «Личными качествами». None, если нет обоих."""
    return section(md, ABOUT_HEAD) or section(md, QUALITIES_HEAD)


def section(md, title):
    """Текст под заголовком."""
    lines = md.splitlines()
    for i, line in enumerate(lines):
        if title.fullmatch(heading(line) or ""):
            body = []
            for x in lines[i + 1:]:
                if (head := heading(x)) is not None:
                    if not body and re.match(r"дополнительн", head, re.I):
                        continue  # «Обо мне», а под ним сразу «Дополнительные сведения:»
                    break
                if x.strip() and not x.startswith("<!--"):  # «<!-- image -->» на месте фото
                    body.append(x.strip())
            return "\n".join(body) or None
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
        body, listed = [], False
        for x in lines[last + 1:stop]:
            if x.startswith("<!--"):
                continue
            if DUTIES_HEAD.search(x) and (x.startswith("#") or x.endswith(":")):
                if not listed:  # до слова «Обязанности:» стояли компания и рассказ о ней
                    body.clear()
                continue
            if heading(x) is not None:
                break
            listed = listed or bool(re.match(r"[-*•]\s", x))
            x = re.sub(r"^(?:[-*•·¢“\".+]\s+)+", "", x)
            body.append(re.sub(r"\s+[®©¢°\"“”]$", "", x))  # так Docling иногда читает значок списка
        rest = plain[last]
        for name in (norm(jobs[n]["company"]), norm(jobs[n]["position"])):
            rest = rest.replace(name, "", 1) if name else rest
        if not body and len(re.findall(r"[^\W\d]{3,}", rest)) > 5:
            return None  # обязанности склеились с шапкой, отделить их может только модель
        result.append(body)
    return result


FOLD = str.maketrans("әғқңөұүһі", "агкноууhи")


def as_written(md, value):
    """Модель иногда упрощает буквы: «Гүлназ» превращает в «Гулназ». Возвращаем написание из резюме."""
    if not value or value.lower() in md.lower():
        return value
    folded, target = md.lower().translate(FOLD), value.lower().translate(FOLD)  # длина строки при замене не меняется
    seen = {md[m.start():m.end()] for m in re.finditer(rf"(?<!\w){re.escape(target)}(?!\w)", folded)}
    return seen.pop() if len(seen) == 1 else value


def in_resume(md, value):
    """Есть ли значение в резюме. Окончания могут отличаться: «живу в Токмоке» -> «Токмок».
    Пустое поле лучше выдуманного: модель может вписать имя или город, которых в файле нет."""
    folded = norm(md).translate(FOLD)
    return all(re.search(rf"\b{re.escape(w[:max(3, len(w) - 2)])}", folded) for w in norm(value).translate(FOLD).split())


COUNTRY = re.compile(r"\b(?:Кыргызстан|Киргизия|Кыргызская Республика|Кыргыз Республикасы|Kyrgyzstan|Kyrgyz Republic|Казахстан|Қазақстан|Казакстан|Kazakhstan"
                     r"|Россия|Российская Федерация|РФ|Russia|Russian Federation|Узбекистан|Өзбекстан|Uzbekistan|Таджикистан|Tajikistan|Беларусь|Belarus|Турция|Turkey)\b", re.I)


# Модель переводит места из английских резюме на русский: «Based in Bishkek» -> «Бишкек»
ENGLISH = dict(x.split("=") for x in ("Кыргызстан=Kyrgyzstan|Казахстан=Kazakhstan|Россия=Russia|Узбекистан=Uzbekistan|Таджикистан=Tajikistan|Беларусь=Belarus|Турция=Turkey"
               "|Бишкек=Bishkek|Ош=Osh|Каракол=Karakol|Джалал-Абад=Jalal-Abad|Токмок=Tokmok|Нарын=Naryn|Талас=Talas|Баткен=Batken|Алматы=Almaty|Астана=Astana"
               "|Шымкент=Shymkent|Караганда=Karaganda|Москва=Moscow|Санкт-Петербург=Saint Petersburg|Ташкент=Tashkent|Душанбе=Dushanbe|Минск=Minsk|Стамбул=Istanbul").split("|"))


def find_place(md):
    """Страна и город из короткой строки «Kyrgyzstan, Bishkek» или «г. Алматы, Казахстан». (None, None), если такой строки нет
    или таких строк с разными местами несколько."""
    places = set()
    for line in md.splitlines():
        line = re.sub(r"^[\W_]*(?:(?:адрес|город|локация|место \w+|проживание|address|location|city)\s*:\s*)?", "", line.strip(), flags=re.I)
        if len(line.split()) > 6 or re.search(r"\d", line):
            continue
        parts = [re.sub(r"^(?:.*\s)?г\.\s*", "", x.strip(" .*_")) for x in re.split(r"[,|]", line) if x.strip(" .*_")]
        if len(parts) == 2 and sum(bool(COUNTRY.fullmatch(x)) for x in parts) == 1:
            places.add(tuple(sorted(parts, key=lambda x: not COUNTRY.fullmatch(x))))
    return places.pop() if len(places) == 1 else (None, None)


def fix_period(md, job):
    """Начало и конец работы так, как они записаны в резюме."""
    for k in ("start", "end"):  # «сентябрь 2 016» -> «сентябрь 2016»
        job[k] = re.sub(r"\b(?:1 ?9|2 ?0) ?\d ?\d\b", lambda m: m[0].replace(" ", ""), job[k]) if job[k] else job[k]
    job["end"] = full_end(md, job["start"], job["end"])
    job["start"], job["end"] = true_month(md, job["start"]), true_month(md, job["end"])


def full_end(md, start, end):
    """Модель иногда теряет год окончания: «Март » вместо «Март 2020». Берём его из записи периода в резюме."""
    if not start or not end or month(end) or any(n in end.lower() for n in NOW):
        return end
    m = re.search(re.escape(start.strip()) + r"\s*[-–—]\s*((?:[^\W\d]+\.?\s+|\d\d[./])?(?:19|20)\d\d)", md, re.I)
    return m[1] if m else end


def without_city(company):
    """«Ак-Булут Карго, Балыкчы» -> «Ак-Булут Карго»."""
    m = re.fullmatch(r"(.+?),\s+([^\W\d_a-z][^\W\d_]+(?:[- ][^\W\d_]+)?)", company or "")
    return m[1] if m and "»" not in m[2] and m[1].count("«") == m[1].count("»") and not re.match(r"(inc|ltd|llc|llp|co|corp)\b", m[2], re.I) else company


def full_company(md, company, position):
    """Модель часто пишет «Берік Қала» вместо «Берік Қала» ЖШС. Берём название целиком из строки резюме."""
    name = norm(company)
    if not name:
        return company
    # делим по запятым вне кавычек, вертикальным чертам и тире с пробелами
    parts = [re.sub(r"^(организация|компания|место работы|работодатель|company|employer):\s*", "", part.strip(" #*"), flags=re.I) for line in md.splitlines() if not re.match(r"\s*[-*•]\s", line) and name in norm(line)
             for part in re.split(r",(?![^«]*»)|\||\s[–—-]\s", line)]
    if any(norm(part) == name for part in parts):
        return company
    for part in parts:
        if name not in norm(part) or (position and norm(position) in norm(part)):
            continue
        extra = norm(part).replace(name, "", 1).split()
        if len(extra) <= 3 and not re.search(r"\d", " ".join(extra)):
            return part
    return company


SKILLS_HEAD = re.compile(r"^[\W_]*[\w ]{0,25}(навык|уме[юн]|компетенц|инструмент|технологи|стек|skills|tools|дағды|көндүм)\w*[\w ,/]{0,25}\W*(\||:|$)|\b(навыки|умею):", re.I | re.M)
KIN = re.compile(r"\b(доч|сын|дет[иея]|реб[её]н|супруг|жен[аыу]\b|мужа?\b|от(ец|ца)\b|мат(ь|ери)\b|брат|сестр|бала|ұлы?м?\b|қыз|кыз|уул|жұбай|жубай|күйеу|son\b|daughter|child|wife|husband|spouse)", re.I)
LINK = re.compile(r"(?:https?://|(?<![@\w./-])(?:[\w-]+\.)*(?:github|gitlab|behance|linkedin|dribbble)\.\w+/)[^\s)>\]|]+", re.I)


# Заголовок раздела навыков состоит только из таких слов, и хотя бы одно из них главное: «Инструменты и навыки»
SKILLS_WORDS = set("навыки умения компетенции инструменты технологии умею стек skills tools дағдылар дағдылары дағдыларым көндүмдөр көндүмдөрү көндүмдөрүм".split())
SKILLS_EXTRA = set("ключевые профессиональные технические компьютерные основные практические мои что я и and технологий hard soft key technical professional кәсіби негізгі кесиптик негизги".split())
CATEGORIES = re.compile(r"(?:\b[A-EА-Е][1E]?,\s+)+[A-EА-Е][1E]?\s+(?:категори|санат)|категори\w*\s+[A-EА-Е][1E]?(?:,\s+[A-EА-Е][1E]?)+\b")
# «уверенное владение React» -> «React», «Умение работать в команде» -> «работать в команде»
LEAD = re.compile(r"^(?:(?:уверенн|свободн|хорош|отличн|глубок|базов)\w+\s+|люблю\s+|умею\s+)*(?:опыт|знани[ея]|навыки?|владе\w+|умени[ея]|работ\w+|(?:офисный )?пакет|программы?|experience|knowledge|proficien\w+)"
                  r"(?:\s+(?:работ\w+|программ\w*|офисн\w+|пакет\w*|с|со|в|на|with|of|in))*\s+", re.I)
SKILL_LEVEL = re.compile(r"\s+[-–—]\s+.*(?:уров|продвинут|базов|уверенн|свободн|отличн|хорош|средн|advanced|basic|intermediate|expert).*$", re.I)
NOT_SKILL = re.compile(r"\b(?:могу|люблю|осваиваю|разбираюсь|стремлюсь)\b|пользователь (?:пк|компьютера)|\bдруги[ех]\b", re.I)
TONGUE = re.compile(r"[-*•\s]*(?:\w+[иы]й язык|(?:русс|англий|казах|кыргыз|киргиз|турец|немец)\w+)\b", re.I)


def is_skills_title(line):
    words = set(norm(line).split())
    return bool(words & SKILLS_WORDS) and words <= SKILLS_WORDS | SKILLS_EXTRA


def find_skills(md):
    """Пункты раздела навыков или None, если раздела нет либо границы между навыками не видны: «Linux Bash Настройка сетей»."""
    lines, body, inside, labelled = [x.strip() for x in md.splitlines()], [], False, False
    for line in lines:
        if not line or line.startswith("<!--"):
            continue
        cells = [x.strip() for x in line.strip("|").split("|")] if line.startswith("|") else []
        label = re.match(r"([^:]{2,60}):(?:\s+(.*))?$", line) if not re.match(r"[-*•]\s", line) else None
        if len(cells) == 2 and is_skills_title(cells[0]):
            body.append(cells[1])
        elif heading(line) is not None or (label and not label[2]):
            inside = is_skills_title(heading(line) or label[1])
            labelled = heading(line) is None
        elif label and is_skills_title(label[1]):
            body.append(label[2])
            inside = False
        elif label and inside and (labelled or OTHER_HEAD.fullmatch(label[1])):
            inside = not labelled  # «Наличие прав: B» это уже другое поле, а «Базы данных: Redis» группа навыков
        elif inside:
            body.append(label[2] if label else line)
    items = []
    for line in dict.fromkeys(body):
        if TONGUE.match(line):
            continue  # «Английский язык - уровень B1» попадёт в языки
        bullet, line = bool(re.match(r"(?:[-*•]|\d+[.)])\s", line)), re.sub(r"^(?:[-*•]\s+)?(?:\d+[.)]\s+)?", "", line)
        parts = split_skills(line)
        if len(parts) == 1 and not bullet and " " in line.strip():
            return None
        items += parts
    return items or None


def split_skills(line):
    """Строка -> отдельные навыки. Запятые в скобках и в «B, C категориялары» не разделяют."""
    line = CATEGORIES.sub(lambda m: m[0].replace(",", "\0"), line)
    line = re.sub(r"\([^)]*\)", lambda m: re.sub(r"[,;]", "\0", m[0]), line)
    line = re.sub(r"(?<=[\w+#)]),?\s+(?:и|and)\s+(?=[A-Z][\w+#]*(?:[\s,;.]|$))", ", ", line) if re.search(r"[A-Za-z0-9+#]\s+(?:и|and)\s+[A-Z]", line) else line
    line = re.sub(r"(?<=[+#])\s+(?=[A-Z])", ", ", line)  # «C++, C# Visual Studio»
    return [re.sub(r"^[^:,(]{2,40}:\s+", "", x.replace("\0", ",").strip()) for x in re.split(r";|,\s+(?!котор|чтобы)|(?<=[\w)])\.\s+(?=[^\W\d_a-zа-я])", line) if x.strip(" .,;\0")]


TECH = {}  # написание в нижнем регистре -> название
for entry in tech.NAMES.replace("\n", "|").split("|"):
    title, _, others = entry.strip().partition("=")
    for x in filter(None, [title, *others.split(",")]):
        TECH[x.lower()] = title
VENDOR = r"(?:(?:adobe|microsoft|ms|apache|atlassian)\s+)?"
TECH_RE = re.compile(rf"(?<![\w.#+-])({VENDOR})(" + "|".join(re.escape(x) for x in sorted(TECH, key=len, reverse=True))
                     + r")(?:\s?v?\d+(?:\.\d+)*)?(?![\w#+]|[-.][a-z])", re.I)
# Не технология, хотя и написано латиницей
GENERIC = re.compile(r"(?:crm|cms|erp|ui|ux|ui/ux|it|smm|seo|pr|hr|kpi|b2b|b2c|pmi|ielts|toefl|iso|soft skills|hard skills)", re.I)
SOFT = re.compile(r"\b(?:communicat|team|leader|manag|strateg|problem|learn|think|creativ|respons|time|present|negotiat|copywrit|writing|organi[sz]|flexib|motivat|"
                  r"detail|analytic|skills?|planning|sales|marketing|english|design|review|testing|development|support|other)\w*", re.I)
# Разделы, где технология не значит навык: курс по Java ещё не опыт, а в рекомендациях речь о других людях
NO_TECH_HEAD = re.compile(r"образован|курс|сертификат|язык|рекоменд|хобби|интерес|увлечен|контакт|білім|тіл|ұсыныс|билим|тил|сунуш|байлан"
                          r"|education|course|certif|language|reference|hobb|interest|contact", re.I)


def find_tech(text, story=False):
    """Технологии по списку из tech.py. story: это рассказ об опыте, а не раздел навыков, поэтому проверка строже."""
    found = []
    for line in text.splitlines():
        line = re.sub(r"\b[Сс](?=[#+])", "C", line)  # русская «С» в «С++»
        cyrillic = re.search(r"[а-яёәғқңөұүһі]", line, re.I)
        for m in TECH_RE.finditer(line):
            name = TECH[m[2].lower()]
            if story and (name in tech.SECTION_ONLY or name in tech.COMMON and (m[2] != name or not cyrillic)):
                continue
            found.append(name if re.match(VENDOR.rstrip("?"), name, re.I) else re.sub(r"\s+", " ", m[1]) + name)
    return found


def clean_skills(items, strict=False):
    """Названия технологий и отдельно остальные пункты: «адаптивная вёрстка», «работа в команде».

    strict: навыки выбрала модель, поэтому короткие сокращения не из списка («CMR») не берём.
    """
    good, phrases = [], []
    for item in (x for line in items for x in split_skills(line)):
        item = re.sub(r"\s+(?:и|және|жана)\s+(?:мног(?:их|о|ое|ие)\b|друг|др\b|т\.?\s?д|т\.?\s?п|прочее).*$", "", item, flags=re.I)
        item = SKILL_LEVEL.sub("", item).strip(" .,;")
        if CATEGORIES.search(item):  # «C» здесь категория прав, а не язык
            phrases.append(item)
            continue
        if names := find_tech(item):
            good += names
            continue
        rest = LEAD.sub("", item)
        if not rest or NOT_SKILL.search(item):
            continue
        rest = re.sub(r"\s*\([^)]*\)", "", rest)
        latin = re.search(r"[a-z]", rest, re.I) and not re.search(r"[а-яёәғқңөұүһі]", rest, re.I)
        if latin and len(rest.split()) <= 4 and (" " not in rest or re.search(r"[A-Z\d]", rest)) and not GENERIC.fullmatch(rest) and not SOFT.search(rest):
            if not (strict and re.fullmatch(r"[A-Z]{2,4}", rest)):
                good.append(rest)  # технология, которой нет в списке
        else:
            phrases.append(item)
    return unique_tech(good), list(dict.fromkeys(phrases))


def unique_tech(names):
    """Без повторов: HTML и HTML5, Office и Microsoft Office это одно и то же. Остаётся более полное название."""
    kept = {}
    for name in names:
        key = name.lower()
        if key in ("html5", "css3"):
            key = key[:-1]
        elif not key.endswith(" sql"):
            key = re.sub(rf"^{VENDOR}", "", key)
        if len(name) > len(kept.get(key, "")):
            kept[key] = name
    if any(k.startswith("1с:") for k in kept):
        kept.pop("1с", None)
    return list(kept.values())


def tech_in_story(md, companies):
    """Технологии из всего остального текста: «О себе», должностей и обязанностей."""
    lines, skip = [], False
    for line in md.splitlines():
        if (head := heading(line)) is not None:
            skip = bool(NO_TECH_HEAD.search(head))
        if not skip and "@" not in line and not re.search(r"https?://|www\.", line):
            for company in filter(None, companies):  # работа в Oracle не значит, что человек знает Oracle
                line = line.replace(company, " ")
            lines.append(line)
    return find_tech("\n".join(lines), story=True)


def find_simple(md):
    """Поля, которые код находит надёжнее и быстрее модели, и поля, в которых он сомневается.

    Код узнаёт почту по виду, но не знает, чья она. Если вариантов несколько, выбирает модель: она видит, что рядом написано.
    """
    found, doubt = {}, set()
    emails = list(dict.fromkeys(x.lower() for x in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", md)))
    if len(emails) > 1:
        doubt.add("email")
    elif emails:
        found["email"] = re.search(re.escape(emails[0]), md, re.I)[0]

    phones = {}
    for x in re.findall(r"(?<![\w.,/-])(?:\+\d|\(?0|8)[\d ()-]{7,}\d", md):
        digits = re.sub(r"\D", "", x)
        if x[0] == "+" and len(digits) >= 10 or len(digits) == (11 if digits[0] == "8" else 10):
            phones.setdefault(digits[-9:], x)  # +7 700… и 8 700… один и тот же номер
    if len(phones) > 1:
        doubt.add("phone")
    elif phones and (one := next(iter(phones.values())))[0] == "+":
        found["phone"] = one

    links, at_work = [], False
    for line in md.splitlines():
        if head := heading(line):
            at_work = bool(WORK_HEAD.fullmatch(head)) or at_work and not (ABOUT_HEAD.fullmatch(head) or OTHER_HEAD.fullmatch(head))
        for x in LINK.findall(line):
            links.append(x.rstrip(".,;"))
            if at_work:  # скорее всего, это сайт работодателя
                doubt.add("portfolio_links")
    if links and "portfolio_links" not in doubt:
        found["portfolio_links"] = list(dict.fromkeys(links))

    births = {}
    for line in md.splitlines():
        m = re.search(r"(?:рожд|родил|туған|туулган|birth|\bborn)\w*[^\d]*(.*)", line, re.I)
        if not m or not (day := birth(m[1]) or birth(line)):
            continue
        if KIN.search(line):
            doubt.add("birth_date")
        else:
            births.setdefault(day, m[1].strip() if birth(m[1]) else line.strip())
    if len(births) == 1:
        doubt.discard("birth_date")
        found["birth_date"] = next(iter(births.values()))
    elif births:
        doubt.add("birth_date")
    return found, doubt


def true_month(md, value):
    """Модель иногда пересказывает дату и путает месяц: «2015 жылғы тамыз» превращает в «2015.07».
    Если такой записи в резюме нет, а месяц с этим годом там один, берём его."""
    year = re.search(r"(?:19|20)\d\d", value or "")
    if not year or norm(value) in norm(md):
        return value
    seen = {}
    for pattern in (rf"\d{{1,2}}[./]{year[0]}", rf"[^\W\d]+\.?\s+{year[0]}", rf"{year[0]}(?:\s*-?\s*(?:жыл\w*|ж\.|г\.))?\s*[^\W\d]+"):
        for x in re.findall(pattern, md):
            if ym := month(x):
                seen.setdefault(ym, x)
    return next(iter(seen.values())) if len(seen) == 1 else value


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


def ask_model(md, model, threads=None, skip=(), about=False, duties=False, on_partial=None, doubt=()):
    options = {"temperature": 0, "num_ctx": 8192, "num_predict": 4096}
    if threads:
        options["num_thread"] = threads
    prompt = PROMPT + (ABOUT_RULE if about else "") + (DUTIES_RULE if duties else "") + "".join(v for k, v in DOUBT_RULES.items() if k in doubt)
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
    if norm(got["country"]) in ("российская федерация", "рф"):  # в списке AKRONTA это «Россия», страница заменит сама
        got = {**got, "country": "Россия"}
    rows = [(k, same(got[k], exp[k]), got[k], exp[k]) for k in
            ("first_name", "last_name", "birth_date", "country", "city", "phone", "email", "title", "about", "no_experience")]
    for k in ("skills", "portfolio_links"):
        for e in exp[k]:
            hit = any(same(e, g) for g in got[k])
            rows.append((k, hit, e if hit else None, e))
        rows += [(k + " (лишнее)", False, g, None) for g in got[k] if not any(same(e, g) for e in exp[k])]
    def tongue(x):  # «Кыргыз тили» и «Кыргыз» — одно и то же, в форме это один пункт списка
        return re.sub(r"\s+(язык|тілі|тили|language)$", "", x["language"].strip().lower())

    for e in exp["languages"]:
        g = next((g for g in got["languages"] if tongue(g) == tongue(e)), None)
        rows.append(("language", g is not None, g and g["language"], e["language"]))
        rows.append((f"level: {e['language']}", g is not None and g["level"] == e["level"], g and g["level"], e["level"]))
    rows += [("language (лишнее)", False, g["language"], None) for g in got["languages"]
             if not any(tongue(e) == tongue(g) for e in exp["languages"])]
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
    md_clean = tidy(md)
    text = split_contacts(split_bullets(md_clean))
    if is_vacancy(text):
        sys.exit("Похоже, это вакансия, а не резюме.")
    (simple, doubt), about, skills = find_simple(text), find_about(text), find_skills(text)
    if not SKILLS_HEAD.search(text):
        doubt.add("skills")
    table = any(x.lstrip().startswith("|") for x in md_clean.splitlines())  # по исходному тексту: в строке контактов тоже бывают черты
    on_partial = None
    if notify:
        ready = {**simple, "about": about, "skills": clean_skills(skills or [])[0]}
        shown = [fill_gaps(ready)]
        notify(shown[0])

        def on_partial(part):
            now = fill_gaps({**part, **{k: v for k, v in ready.items() if v}})
            if now != shown[0]:
                shown[0] = now
                notify(now)
    raw, r = ask_model(text, model, threads, skip=simple, about=about is None, duties=table, on_partial=on_partial, doubt=doubt)
    raw.update(simple)
    raw.setdefault("about", about)
    if about is None and raw["about"] and re.search(r"@|\+?\d[\d ()-]{8,}\d", raw["about"]):
        raw["about"] = None  # раздела «О себе» нет, и модель переписала в него всё резюме вместе с контактами
    retry, first = False, None
    for job in raw["experience"]:
        fix_period(text, job)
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
    for key in ("country", "city"):
        english = ENGLISH.get(raw[key] or "")
        if english and not in_resume(text, raw[key]) and re.search(rf"\b{english}\b", text):
            raw[key] = english
    for key in ("first_name", "last_name", "country", "city", "title"):
        raw[key] = as_written(text, raw[key]) if in_resume(text, raw[key]) else None
    # Модель может перевести «Kyrgyzstan, Bishkek» на русский или пропустить. Тогда берём место из строки резюме
    country, city = find_place(text)
    if country and not (raw["country"] and raw["city"]):
        raw["country"], raw["city"] = country, raw["city"] or city
    if raw["email"] and raw["email"].lower() not in text.lower():
        raw["email"] = None
    digits = re.sub(r"\D", "", raw["phone"] or "")
    if len(digits) < 9 or digits[-9:] not in re.sub(r"\D", "", text):  # короче бывает у заглушки «+7 (ХХХ) ХХХ-ХХ-ХХ»
        raw["phone"] = None
    listed, raw["skill_phrases"] = clean_skills(skills) if skills else clean_skills(
        [as_written(text, x) for x in raw["skills"] if any(in_resume(text, w) for w in x.split())], strict=True)
    raw["skills"] = unique_tech(listed + tech_in_story(text, [job["company"] for job in raw["experience"]]))
    for job in raw["experience"]:
        job["company"], job["position"] = as_written(text, without_city(job["company"])), as_written(text, job["position"])
        fix_period(text, job)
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
    out.mkdir(parents=True, exist_ok=True)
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
