import argparse
import accounts
import base64
import hashlib
import json
import mimetypes
import ipaddress
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Timer

from core import choose_local, fits, pack, parse, conflict_groups, conflict_lines
from core import FEDERAL_CAP, brief_selection, speaker_notes
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent / "runtime"))
from presentation import generate
from visuals import recognize
import semantic

ROOT = Path(__file__).resolve().parent
LIMITS = (12, 24, 36, 48)
def local_only(event, args):
    if event == "socket.connect":
        address = args[1]
        if not isinstance(address, tuple) or not ipaddress.ip_address(address[0]).is_loopback:
            raise PermissionError("Разрешены только локальные подключения.")


sys.addaudithook(local_only)
from features import annotate, edit, export, sign
FILES = {
    "/auth.js": "static/auth.js", "/": "static/index.html", "/app.js": "static/app.js", "/style.css": "static/style.css",
    "/Geologica.ttf": "static/Geologica.ttf", "/logo.svg": "static/logo.svg",
    "/mark.png": "static/mark.png", "/demo.txt": "examples/01-ege.txt", "/facts.txt": "examples/08-facts.txt", "/data.txt": "examples/06-data.txt",
    "/check.svg": "static/check.svg", "/background-1.png": "static/background-1.png",
    "/background-2.png": "static/background-2.png",
}


def run_job(payload):
    started = time.perf_counter()
    if not isinstance(payload, dict):
        raise ValueError("Ожидается объект с текстом доклада.")
    source, title, candidates, skipped = parse(payload.get("source"))
    limit = payload.get("limit", 36)
    picks = payload.get("selected")
    if type(limit) is not int or limit not in LIMITS:
        raise ValueError("Выберите допустимый лимит тезисов.")
    federal = payload.get("federal", False)
    if type(federal) is not bool:
        raise ValueError("Выберите формат презентации.")
    slide_limit = payload.get("slideLimit", FEDERAL_CAP) if federal else None
    if federal:
        if type(slide_limit) is not int or not 3 <= slide_limit <= FEDERAL_CAP:
            raise ValueError("Выберите от 3 до 10 слайдов.")
        limit = 2 * (slide_limit - 2)
    mode = "Локальный отбор"
    warning = ""
    automatic = picks is None
    if automatic:
        ranking = None
        if payload.get("model") is True:
            try:
                ranking = semantic.rank(title, candidates)
                picks = ranking[:limit]
                mode = semantic.NAME
            except (OSError, ValueError, RuntimeError, semantic.ModelLoadError):
                warning = "Ошибка запуска MiniLM. Использован резервный отбор по структуре текста."
        if federal:
            pool = candidates
            if ranking:
                allowed = set(ranking)
                pool = [item for item in candidates if item.id in allowed]
            picks = [item.id for item in brief_selection(title, pool, picks, slide_limit, ranking)]
        elif picks is None:
            picks = choose_local(candidates, limit)
    else:
        if (not isinstance(picks, list) or not 1 <= len(picks) <= 140 or
                any(type(i) is not int or not 1 <= i <= len(candidates) for i in picks) or
                len(set(picks)) != len(picks)):
            raise ValueError("Выберите хотя бы один тезис из списка.")
        mode = "Ручной отбор"
    keep = set(picks)
    selected = [item for item in candidates if item.id in keep]
    if automatic and not federal and len(pack(title, selected)) > 15:
        ranked = choose_local(selected, len(selected))
        if ranking:
            ranked = [i for i in ranking if i in keep]
        # Sample across the whole report to retain the closing section.
        for size in range(len(ranked) - 1, 0, -1):
            if ranking:
                ids = set(ranked[:size])
            else:
                ids = {ranked[round(i * (len(ranked) - 1) / max(1, size - 1))] for i in range(size)}
            selected = [item for item in candidates if item.id in ids]
            if len(pack(title, selected)) <= 15:
                keep = ids
                warning += " Для объёма до 15 слайдов часть тезисов исключена. Проверьте выбор."
                break
    groups = conflict_groups(candidates)
    conflicts = conflict_lines(groups)
    if conflicts:
        lines = ", ".join(map(str, sorted({n for group in conflicts for n in group})[:20]))
        warning += " Похожие фразы содержат разные числа. Проверьте строки " + lines + "."
    plan = pack(title, selected, federal)
    if federal and len(plan) > slide_limit:
        raise ValueError(f"Слайдов с учётом обложки и завершения — {len(plan)}. Уменьшите их количество до {slide_limit}, сняв часть отметок.")
    notes = speaker_notes(plan)
    deck, rows = generate(source, title, selected, notes, slide_limit)
    slides = [{"title": next(iter(fields.values())).text,
               "bullets": [q.text for q in list(fields.values())[1:]],
               "type": {1: "cover", 9: "body", 21: "end"}[variant],
               "visual": recognize(fields) if variant == 9 else None,
               "full": variant == 9 and not fits(fields[8].text.expandtabs(8), 30, 3)}
              for variant, fields in plan]
    for slide, lines in zip(slides, notes):
        slide["notes"] = lines
    result = {
        "elapsed": round(time.perf_counter() - started, 2), "mode": mode, "warning": warning,
        "pptx": base64.b64encode(deck).decode("ascii"),
        "federal": federal, "slideLimit": slide_limit, "slides": slides, "omittedLongLines": skipped, "selected": sorted(keep),
        "candidates": [{"id": t.id, "text": t.quote.text, "heading": t.heading.text,
                        "line": t.quote.line, "section": t.heading.start,
                        "full": t.full_slide()} for t in candidates],
        "audit": {
            "selectionMode": mode,
            "speakerNotes": notes, "sourceSha256": hashlib.sha256(source.encode()).hexdigest(),
            "normalizedSource": source, "pptxSha256": hashlib.sha256(deck).hexdigest(),
            "conflicts": groups, "possibleConflictsByLine": conflicts, "numericOccurrences": len(rows), "rows": rows,
        },
    }


    annotate(result, plan, candidates)
    result["elapsed"] = round(time.perf_counter() - started, 2)
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def send_data(self, code, kind, body):
        self.send_response(code)
        if hasattr(self, "session_cookie"):
            self.send_header("Set-Cookie", self.session_cookie)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json(self, code, data):
        self.send_data(code, "application/json; charset=utf-8",
                       json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def valid_host(self):
        return self.headers.get("Host") in {
            "127.0.0.1:%s" % self.server.server_port, "localhost:%s" % self.server.server_port,
        }

    def token(self):
        return accounts.cookie_digest(self.headers.get("Cookie"))

    def set_cookie(self, token):
        seconds = accounts.LIFETIME if token else 0
        self.session_cookie = (f"{accounts.COOKIE}={token}; Max-Age={seconds}; "
                               "Path=/; HttpOnly; SameSite=Strict")

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return
        user = accounts.current(self.token())
        if self.path == "/" and not user:
            self.send_data(200, "text/html; charset=utf-8", (ROOT/"static/auth.html").read_bytes())
        elif not user and self.path in ("/api/config", "/demo.txt", "/data.txt", "/facts.txt", "/app.js"):
            self.json(401, {"error":"Войдите в аккаунт."})
        elif self.path == "/api/config":
            self.json(200, {"model": semantic.NAME, "login":user})
        elif self.path in FILES:
            path = ROOT / FILES[self.path]
            kind = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
            self.send_data(200, kind + ("; charset=utf-8" if kind.startswith("text/") else ""),
                           path.read_bytes())
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin") != "http://" + self.headers["Host"]:
            self.send_error(403)
            return
        if self.path not in ("/api/login", "/api/register", "/api/logout", "/api/generate", "/api/edit", "/api/export"):
            self.send_error(404)
            return
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("Используйте формат JSON.")
            size = int(self.headers.get("Content-Length", 0))
            maximum = 730000 if self.path == "/api/generate" else 4096
            if self.path in ("/api/edit","/api/export"):
                maximum = 16000000
            if not 0 < size <= maximum:
                raise ValueError("Текст превышает допустимый размер.")
            token = self.token()
            if self.path == "/api/logout":
                accounts.logout(token)
                self.set_cookie("")
                self.json(200, {"ok":True})
                return
            if self.path in ("/api/register", "/api/login"):
                status, value = accounts.authenticate(json.loads(self.rfile.read(size)),
                                                      self.path == "/api/register", token)
                if status == 200:
                    self.set_cookie(value)
                self.json(status, {"ok":True} if status == 200 else {"error":value})
                return
            if not accounts.current(token):
                self.json(401, {"error":"Войдите в аккаунт."})
                return
            request = json.loads(self.rfile.read(size))
            if not isinstance(request,dict):
                raise ValueError("Некорректный формат запроса.")
            if self.path == "/api/export":
                archive = export(request, token)
                if accounts.current(token):
                    self.send_data(200, "application/zip", archive)
                else:
                    self.json(401, {"error":"Сеанс завершён."})
                return
            result = edit(request, token) if self.path == "/api/edit" else run_job(request)
            result["signature"] = sign(result, token)
            if not accounts.current(token):
                self.json(401, {"error":"Сеанс завершён."})
                return
        except (ValueError, UnicodeError) as err:
            self.json(400, {"error": str(err)})
        except Exception:
            self.json(500, {"error": "Не удалось сформировать PPTX. Проверьте комплектность приложения."})
        else:
            self.json(200, result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Локальный ассистент Минобра")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--no-browser", action="store_true")
    args = cli.parse_args()
    accounts.initialize()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = "http://127.0.0.1:%d" % server.server_port
        print("Ассистент Минобра — " + url, flush=True)
        if not args.no_browser:
            Timer(.4, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


