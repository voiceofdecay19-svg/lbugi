import json
import mimetypes
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import providers, system_info
from .store import Store


ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
MAX_BODY = 16_384


class HexedServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "HEXED/0.1"
    store = None

    def log_message(self, fmt, *args):
        return

    def _json(self, value, status=200):
        data = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _valid_local_request(self):
        host_header = self.headers.get("Host", "")
        host = urlparse(f"//{host_header}").hostname
        if host not in {"127.0.0.1", "localhost"}:
            return False
        origin = self.headers.get("Origin")
        if origin:
            parsed = urlparse(origin)
            if parsed.scheme != "http" or parsed.netloc.lower() != host_header.lower():
                return False
        return True

    def _body(self):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise ValueError("Content-Type must be application/json.")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid Content-Length.") from error
        if length < 1 or length > MAX_BODY:
            raise ValueError(f"Request body must be between 1 and {MAX_BODY} bytes.")
        try:
            value = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("Request body must be valid JSON.") from error
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object.")
        return value

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/state":
            self._json({
                "system": system_info.snapshot(),
                "tasks": self.store.list_tasks(),
                "memories": self.store.list_memories(),
                "activity": self.store.list_activity(),
                "provider": self.store.get_provider() or "not configured",
            })
        elif parsed.path == "/api/health":
            self._json({"status": "operational", "name": "HEXED"})
        elif parsed.path == "/":
            self._static(STATIC / "index.html")
        elif parsed.path.startswith("/static/"):
            relative = unquote(parsed.path.removeprefix("/static/"))
            target = (STATIC / relative).resolve()
            if STATIC.resolve() not in target.parents or not target.is_file():
                self._json({"error": "Not found."}, 404)
            else:
                self._static(target)
        else:
            self._json({"error": "Not found."}, 404)

    def do_POST(self):
        if not self._valid_local_request():
            self._json({"error": "Requests must originate from the local HEXED interface."}, 403)
            return
        try:
            body = self._body()
            if self.path == "/api/tasks":
                task = self.store.add_task(self._string(body, "title", 500))
                self._json({"task": task}, 201)
            elif self.path.startswith("/api/tasks/") and self.path.endswith("/status"):
                task_id = unquote(self.path.removeprefix("/api/tasks/").removesuffix("/status").strip("/"))
                status = self._string(body, "status", 16)
                if self.store.set_task_status(task_id, status):
                    self._json({"updated": True})
                else:
                    self._json({"error": "Task not found."}, 404)
            elif self.path == "/api/memories":
                memory = self.store.add_memory(self._string(body, "content", 4000))
                self._json({"memory": memory}, 201)
            elif self.path == "/api/provider":
                provider = self._string(body, "provider", 32).lower()
                if provider not in providers.SUPPORTED_PROVIDERS:
                    raise ValueError("Choose a supported AI provider.")
                self.store.set_provider(provider)
                self._json({"provider": provider})
            elif self.path == "/api/chat":
                prompt = self._string(body, "message", 4000)
                self.store.add_message("user", prompt)
                history = self.store.recent_messages()
                try:
                    answer = providers.complete(history, self.store.get_provider())
                except providers.ProviderError as error:
                    self._json({"error": str(error)}, 503)
                    return
                self.store.add_message("assistant", answer["text"])
                self._json({"reply": answer["text"], "provider": answer["provider"], "model": answer["model"]})
            else:
                self._json({"error": "Not found."}, 404)
        except ValueError as error:
            self._json({"error": str(error)}, 400)

    def do_DELETE(self):
        if not self._valid_local_request():
            self._json({"error": "Requests must originate from the local HEXED interface."}, 403)
            return
        if self.path.startswith("/api/memories/"):
            memory_id = unquote(self.path.removeprefix("/api/memories/"))
            if self.store.delete_memory(memory_id):
                self._json({"deleted": True})
            else:
                self._json({"error": "Memory not found."}, 404)
        else:
            self._json({"error": "Not found."}, 404)

    @staticmethod
    def _string(body, key, limit):
        value = body.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{key} must contain 1–{limit} characters.")
        return value.strip()

    def _static(self, path):
        try:
            data = path.read_bytes()
        except OSError:
            self._json({"error": "Interface asset unavailable."}, 500)
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; connect-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(data)


def run():
    host = "127.0.0.1"
    port = int(os.environ.get("HEXED_PORT", "8765"))
    try:
        Handler.store = Store()
        server = HexedServer((host, port), Handler)
    except OSError as error:
        raise SystemExit(f"Could not bind HEXED to {host}:{port}: {error}") from error
    url = f"http://{host}:{port}"
    print(f"HEXED is ready at {url}")
    threading.Timer(1, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nHEXED shutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
