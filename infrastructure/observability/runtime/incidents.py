"""Bounded local Alertmanager receiver. Accepts and stores allowlisted metadata only."""

import json
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

FILE = Path("/incidents/history.json")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9]{1,40}")
IDENTITY = re.compile(r"[a-z0-9_.:-]{1,96}")
ALLOWED = frozenset({
    "TargetDown", "ServiceNotReady", "HighContainerCPU", "HighContainerMemory",
    "HighAPIErrorRate", "SlowAPI", "PostgreSQLConnectionsHigh", "RabbitMQBacklog",
    "DeadLetterQueueGrowing", "PaymentFailures", "NotificationFailures",
})


def read():
    if not FILE.exists():
        return []
    return json.loads(FILE.read_text(encoding="utf-8"))


def timestamp(value):
    return datetime.fromisoformat(value).isoformat() if isinstance(value, str) else ""


def sanitize(alert):
    labels = alert.get("labels", {})
    state = alert.get("status")
    name = labels.get("alertname")
    fingerprint = alert.get("fingerprint", "")
    if name not in ALLOWED or state not in {"firing", "resolved"} or not re.fullmatch(r"[a-f0-9]{16}", fingerprint):
        return None
    result = dict(name=name, status=state, fingerprint=fingerprint, started_at=timestamp(alert.get("startsAt")))
    if state == "resolved":
        result["ended_at"] = timestamp(alert.get("endsAt"))
    for field in ("service", "instance", "job", "queue", "severity"):
        value = labels.get(field, "")
        if isinstance(value, str) and IDENTITY.fullmatch(value):
            result[field] = value
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, document):
        body = json.dumps(document).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != "/incidents":
            return self.reply(404, {})
        try:
            self.reply(200, {"incidents": list(reversed(read()))})
        except (ValueError, OSError):
            self.reply(503, {})

    def do_POST(self):
        if self.path != "/alerts":
            return self.reply(404, {})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 131072:
                return self.reply(413, {})
            history = read()
            keys = {(item["fingerprint"], item["started_at"], item["status"]) for item in history}
            for alert in json.loads(self.rfile.read(length))["alerts"][:100]:
                entry = sanitize(alert)
                if entry:
                    key = entry["fingerprint"], entry["started_at"], entry["status"]
                    if key not in keys:
                        keys.add(key)
                        history.append(entry)
            temp = FILE.with_suffix(".tmp")
            temp.write_text(json.dumps(history[-100:]), encoding="utf-8")
            temp.replace(FILE)
        except (ValueError, TypeError, AttributeError, KeyError):
            return self.reply(400, {})
        except OSError:
            return self.reply(503, {})
        self.reply(200, {})


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 9190), Handler).serve_forever()
