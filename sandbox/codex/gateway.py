"""Private, per-job Ollama relay. No credential forwarding or arbitrary destinations."""
import http.client
import json
import os
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Gateway(BaseHTTPRequestHandler):
    def forward(self, allowed):
        if self.path not in allowed:
            return self.send_error(404)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= 1024 * 1024:
                return self.send_error(413)
            body = self.rfile.read(length)
            if self.command == "POST":
                data = json.loads(body)
                if data.get("model") != os.environ["PILOT_MODEL"]:
                    return self.send_error(403)
            connection = http.client.HTTPConnection("host.docker.internal", 11434, timeout=120)
            try:
                connection.request(self.command, self.path, body, {"Content-Type": "application/json"})
                response = connection.getresponse()
                self.send_response(response.status)
                self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
                self.end_headers()
                while chunk := response.read1(8192):
                    self.wfile.write(chunk)
                    self.wfile.flush()
            finally:
                connection.close()
        except (ValueError, OSError, http.client.HTTPException):
            self.close_connection = True

    def do_GET(self):
        self.forward({"/api/tags", "/api/version", "/v1/models"})

    def do_POST(self):
        self.forward({"/api/show", "/api/chat", "/v1/chat/completions", "/v1/responses"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer((socket.gethostbyname("model"), 8080), Gateway).serve_forever()
