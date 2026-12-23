# Прототип «Создать резюме»

Страница читает резюме в PDF или Word (DOC и DOCX) и сама заполняет поля. Docling достаёт текст, модель Qwen3 4B раскладывает его по полям. Всё работает на вашем компьютере, резюме никуда не отправляется.

## Запуск

Нужны 16 ГБ памяти, 25 ГБ на диске, Git и Docker: [Docker Desktop](https://docs.docker.com/get-started/get-docker/) для Windows и macOS или [Docker Engine с Compose](https://docs.docker.com/engine/install/) для Linux. Ollama и Python ставить не надо. Для скачивания нужен [SSH-ключ в GitHub](https://github.com/settings/keys).

```
git clone git@github.com:azamat-turdubekov/resume-ml.git resume-prototype
cd resume-prototype
docker compose up
```

При первом запуске скачается около 8,5 ГБ. Если загрузка оборвалась, выполните `docker compose up` ещё раз. Потом интернет не нужен.

Когда появится строка «Готово», откройте http://localhost:8000 и нажмите «Выбрать файл». Для пробы возьмите выдуманное резюме из папки `test-set`.

На процессоре одно резюме занимает 1-2 минуты, на слабом компьютере дольше. Поля появляются по мере разбора, их можно сразу править.

| Что нужно | Команда |
| --- | --- |
| Остановить | Ctrl+C в терминале |
| Запустить снова | `docker compose up` |
| Обновить | `git pull`, затем `docker compose up --build` |
| Удалить образы и модель | `docker compose down -v --rmi all` |

## Если не работает

- **«Cannot connect to the Docker daemon».** Docker не запущен.
- **«port is already allocated» или «address already in use».** Порт 8000 занят. Создайте файл `.env` со строкой `PORT=8010`, запустите снова и откройте http://localhost:8010.
- **Разбор обрывается, ollama останавливается.** Не хватает памяти. Закройте лишние программы. В Docker Desktop на macOS поставьте Settings > Resources > Memory не меньше 10 ГБ. В Windows Docker берёт половину памяти компьютера, это меняется в файле `.wslconfig`.
- **Другая ошибка.** Выполните `docker compose logs > log.txt` и пришлите файл. Текста резюме в нём обычно нет, но проверьте перед отправкой.

## Для разработки

Страница запускается без Docker, Ollama установлена на компьютере:

```
ollama pull qwen3:4b-instruct-2507-q4_K_M
docker compose -f docker-compose.dev.yml up -d
python app.py
```

Для файлов .doc на компьютере нужен LibreOffice. В версии с `docker compose up` он уже есть.

- `extract.py`: разбор одного резюме, `python extract.py файл.pdf`
- `tech.py`: список технологий, которые попадают в навыки. Если какой-то не хватает, допишите её туда
- `run_all.py`: прогон всех резюме из `test-set` и сверка с правильными ответами
- `test-hard`: ещё девять выдуманных резюме с ловушками, например с чужим телефоном. Запуск: `python run_all.py --dir test-hard --out results/hard`
- `test-wide`: десять выдуманных резюме разных профессий, длины и оформления. Запуск: `python run_all.py --dir test-wide --out results/wide`
- `test-skills`: шесть выдуманных резюме с трудными разделами навыков: группы, уровни, длинные фразы. Запуск: `python run_all.py --dir test-skills --out results/skills`
- `test-it`: восемь выдуманных IT-резюме. Запуск: `python run_all.py --dir test-it --out results/it`
- `test-samples`: четыре образца резюме с сайтов, три из них в старом формате .doc, и одна вакансия, которую страница должна отклонить. Запуск: `python run_all.py --dir test-samples --out results/samples`
- `app.py`, `web/`: страница и её списки
- `tessdata/`: языковые файлы Tesseract для сканов на русском, казахском и кыргызском

Запустить обе версии сразу не получится: порт 8000 у них общий.

## Резюме в git не добавляем

В `test-set`, `test-hard`, `test-wide`, `test-skills` и `test-it` только выдуманные люди, в `test-samples` образцы с сайтов. Остальные PDF и Word, папка `results` и журналы закрыты в `.gitignore`, потому что в них личные данные.
