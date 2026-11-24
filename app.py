import argparse
import json
import os
import sys
import threading
import traceback
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from ir.dataset import DatasetLoader
from ir.engine import RetrievalModel, SparkIndexer


ROOT = Path(__file__).resolve().parent
DEFAULT_DATASET = ROOT / "2. Technology"


class IRApplication:
    def __init__(self, initial_path):
        self.loader = DatasetLoader()
        self.indexer = SparkIndexer()
        self.lock = threading.Lock()
        self.state = None
        self.replace(self.loader.from_path(initial_path), Path(initial_path).name)

    def replace(self, documents, label):
        with self.lock:
            model = RetrievalModel(documents, self.indexer.build(documents))
            revision = self.state[0]["revision"] + 1 if self.state else 1
            tables = {**model.tables(), "source": label, "revision": revision}
            self.state = (tables, model)
            return tables


class RequestHandler(BaseHTTPRequestHandler):
    assets = {
        "/": ("index.html", "text/html"),
        "/style.css": ("style.css", "text/css"),
        "/app.js": ("app.js", "text/javascript"),
    }

    def verify_host(self):
        host = self.headers.get("Host")
        allowed = {f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}"}
        origin = self.headers.get("Origin")
        if host not in allowed or (origin and origin != f"http://{host}"):
            self.send_error(403)
            return False
        return True

    def do_GET(self):
        if not self.verify_host():
            return
        path = urlsplit(self.path).path
        if path == "/api/dataset":
            self.send_json(self.server.app.state[0])
        elif path in self.assets:
            filename, mime = self.assets[path]
            self.respond((ROOT / "static" / filename).read_bytes(), mime)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.verify_host():
            return
        try:
            app = self.server.app
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= DatasetLoader.max_bytes + 1024 * 1024:
                raise ValueError("Request is empty or exceeds the size limit.")
            path = urlsplit(self.path).path
            body = self.rfile.read(size)
            if path == "/api/upload":
                content_type = self.headers.get("Content-Type", "")
                if not content_type.startswith("multipart/form-data;"):
                    raise ValueError("Select files to upload.")
                message = BytesParser(policy=policy.default).parsebytes(
                    f"Content-Type: {content_type}\r\n\r\n".encode() + body
                )
                files = [
                    (part.get_filename(), part.get_payload(decode=True))
                    for part in message.iter_parts() if part.get_filename()
                ]
                label = files[0][0] if len(files) == 1 else "Uploaded collection"
                self.send_json(app.replace(app.loader.from_files(files), label))
            elif path == "/api/path":
                user_path = json.loads(body)["path"].strip().strip('"')
                if not user_path:
                    raise ValueError("Enter a file or folder path.")
                path = Path(user_path).expanduser().resolve()
                self.send_json(app.replace(app.loader.from_path(path), path.name or str(path)))
            elif path == "/api/search":
                query = json.loads(body)
                tables, model = app.state
                if query["revision"] != tables["revision"]:
                    self.send_json({"error": "The dataset changed. Reload the page to search it."}, 409)
                    return
                self.send_json(model.search(query["expression"]))
            else:
                self.send_error(404)
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as error:
            self.send_json({"error": str(error)}, 400)
        except Exception:
            self.log_error("%s", traceback.format_exc())
            self.send_json({"error": "Processing failed. Check the server terminal for details."}, 500)

    def send_json(self, payload, status=200):
        self.respond(json.dumps(payload, ensure_ascii=False).encode(), "application/json", status)

    def respond(self, body, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description="Run the local Information Retrieval app.")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET))
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    with ThreadingHTTPServer(("127.0.0.1", args.port), RequestHandler) as server:
        print("Building the positional index with Spark…", flush=True)
        server.app = IRApplication(args.dataset)
        print(f"Open http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.app.indexer.spark.stop()


if __name__ == "__main__":
    main()
