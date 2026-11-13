#!/usr/bin/env python3
"""gst-itc-analyzer — GST tool — see README.md

    python3 app.py            # serves on http://localhost:8000
    PORT=9001 python3 app.py  # custom port

Deterministic rule engine — no LLM, no keys, no invented data.
All figures come from the user's own inputs + the rules stated in
README.md. Estimates only — verify on gst.gov.in / with a CA.

POST /api/calc {inputs} -> result
POST /api/save {"result","meta"?} -> id
GET  /api/items / GET /api/item/<id>
POST /api/delete {"id"}
GET  /api/export/<id>?fmt=md|txt|json
GET  /api/status
GET  / -> index.html
"""
import json
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import gst_itc_analyzer as gst_engine
import storage

BASE = os.path.dirname(os.path.abspath(__file__))
MAX_BODY = 262144


class Handler(BaseHTTPRequestHandler):
    server_version = "GstItcAnalyzer/1.0"

    def _send(self, code, body, ctype="application/json; charset=utf-8",
              extra=None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY:
            return None, "empty or too large body (max %d KB)" % (MAX_BODY // 1024)
        try:
            body = self.rfile.read(length)
        except Exception:
            return None, "could not read request body"
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None, "invalid JSON body"
        if not isinstance(parsed, dict):
            return None, "JSON body must be an object"
        return parsed, None

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(BASE, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif path == "/api/status":
            self._json({"ok": True, "app": "gst-itc-analyzer", "llm": "none (rule engine)"})
        elif path == "/api/items":
            self._json({"items": storage.list_docs()})
        elif path.startswith("/api/item/"):
            entry = storage.get_doc(path.rsplit("/", 1)[-1])
            if entry is None:
                self._json({"error": "not found"}, 404)
            else:
                self._json({"entry": entry})
        elif path.startswith("/api/export/"):
            entry_id = path.rsplit("/", 1)[-1]
            fmt = urllib.parse.parse_qs(
                urllib.parse.urlparse(self.path).query).get("fmt", ["md"])[0]
            entry = storage.get_doc(entry_id)
            if entry is None:
                self._json({"error": "not found"}, 404)
                return
            try:
                body, ctype, ext = _export(entry, fmt)
            except _MalformedEntry:
                self._json({"error": "stored entry is malformed"}, 400)
                return
            if body is None:
                self._json({"error": "unknown format (use md, txt, json)"},
                           400)
                return
            self._send(200, body, ctype,
                       {"Content-Disposition":
                        'attachment; filename="gst-itc-analyzer-%s.%s"'
                        % (entry_id, ext)})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/calc":
            payload, err = self._read_json()
            if payload is None:
                self._json({"error": err}, 400)
                return
            try:
                inp = gst_engine.parse_inputs(payload)
                result = gst_engine.build(inp)
            except ValueError as e:
                self._json({"error": str(e)}, 400)
                return
            self._json({"ok": True, "result": result})
        elif path == "/api/save":
            payload, err = self._read_json()
            if payload is None:
                self._json({"error": err}, 400)
                return
            result = payload.get("result")
            if not isinstance(result, dict) or "title" not in result:
                self._json({"error": "result (computed output) required"},
                           400)
                return
            entry = storage.save_doc(result, payload.get("meta") or {})
            self._json({"ok": True, "id": entry["id"]})
        elif path == "/api/delete":
            payload, err = self._read_json()
            if payload is None:
                self._json({"error": err}, 400)
                return
            if storage.delete_doc(payload.get("id", "")):
                self._json({"ok": True})
            else:
                self._json({"error": "not found"}, 404)
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass


def _export(entry, fmt):
    r = entry.get("result", {})
    if fmt == "json":
        return (json.dumps(entry, ensure_ascii=False, indent=1),
                "application/json; charset=utf-8", "json")
    if fmt in ("md", "txt"):
        try:
            body = gst_engine.export_text(r, fmt)
        except (ValueError, KeyError, TypeError):
            raise _MalformedEntry()
        ctype = "text/markdown; charset=utf-8" if fmt == "md" \
            else "text/plain; charset=utf-8"
        return body, ctype, fmt
    return None, None, None


class _MalformedEntry(Exception):
    pass


def main():
    port = int(os.environ.get("PORT", "8000"))
    srv = HTTPServer(("127.0.0.1", port), Handler)
    print("gst-itc-analyzer on http://localhost:%d" % port, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
