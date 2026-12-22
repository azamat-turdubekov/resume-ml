"""Прототип страницы «Создать резюме»: поля мастера заполняются из PDF или Word.

    python app.py        и откройте http://localhost:8000

Всё работает на этом компьютере. Загруженный файл удаляется сразу после разбора, результат не сохраняется.
"""
import argparse
import json
import tempfile
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import extract

WEB = Path(__file__).parent / "web"
FILES = {"/": (WEB / "index.html", "text/html; charset=utf-8"),
         "/lists.js": (WEB / "lists.js", "text/javascript; charset=utf-8"),
         **{f"/fonts/{f.name}": (f, "font/woff2") for f in (WEB / "fonts").glob("*.woff2")}}
MAX_SIZE = 20 * 1024 * 1024
busy = threading.Lock()  # модель занимает весь процессор, поэтому резюме разбираем по одному


def view(raw):
    """Поля для страницы: нормализованные, плюс уровень языка словами из резюме."""
    fields = extract.normalize(raw)
    for shown, source in zip(fields["languages"], raw["languages"]):
        shown["source"] = source["level"]
    return fields


class Handler(BaseHTTPRequestHandler):
    def local(self):
        """Только запросы с этой же страницы: чужой сайт в браузере не должен достучаться до сервера."""
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin in {f"http://{h}" for h in hosts})

    def answer(self, code, body, kind="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local():
            self.answer(403, b"")
        elif self.path in FILES:
            path, kind = FILES[self.path]
            self.answer(200, path.read_bytes(), kind)
        else:
            self.answer(404, b"")

    def do_POST(self):
        if not self.local():
            return self.answer(403, b"")
        if self.path != "/api/parse":
            return self.answer(404, b"")
        size = int(self.headers.get("Content-Length") or 0)
        suffix = Path(unquote(self.headers.get("X-Filename", ""))).suffix.lower()
        if suffix not in (".pdf", ".doc", ".docx"):
            self.close_connection = True
            return self.answer(400, "Подходят только файлы PDF, DOC и DOCX.".encode())
        if not 0 < size <= MAX_SIZE:
            self.close_connection = True
            return self.answer(400, "Файл пустой или больше 20 МБ.".encode())
        data = self.rfile.read(size)
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        def send(**event):
            self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
            self.wfile.flush()

        try:
            if not busy.acquire(blocking=False):
                return send(type="error", text="Сейчас разбирается другое резюме. Подождите и попробуйте снова.")
            try:
                with tempfile.TemporaryDirectory() as folder:
                    path = Path(folder) / f"resume{suffix}"
                    path.write_bytes(data)
                    send(type="reading")
                    report = extract.process(path, self.server.model, out=None,
                                             notify=lambda raw: send(type="fields", fields=view(raw)))
                send(type="done", fields=view(report["raw"]), seconds=report["seconds"])
            finally:
                busy.release()
        except (BrokenPipeError, ConnectionResetError):
            pass  # страницу закрыли или нажали «Остановить»
        except SystemExit as e:
            send(type="error", text=str(e).splitlines()[0])
        except Exception:
            traceback.print_exc()
            send(type="error", text="Не получилось разобрать файл. Подробности в терминале.")

    def log_message(self, *args):
        pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1", help="0.0.0.0 нужен только внутри контейнера")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--model", default=extract.MODEL)
    a = p.parse_args()
    extract.wait_ready()
    server = ThreadingHTTPServer((a.host, a.port), Handler)
    server.model = a.model
    print(f"Готово: http://localhost:{a.port}  (остановить: Ctrl+C)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
