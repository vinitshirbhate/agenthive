"""Runs in the trusted test client container, separately from app.py."""
import http.client
import json
import time


def verify():
    for _ in range(30):
        connection = http.client.HTTPConnection("candidate", 8080, timeout=2)
        try:
            connection.request("GET", "/health")
            response = connection.getresponse()
            body = response.read(4097)
            return response.status == 200 and len(body) <= 4096 and json.loads(body) == {"status": "ok"}
        except (ConnectionRefusedError, ConnectionResetError):
            time.sleep(.2)
        finally:
            connection.close()
    return False


if __name__ == "__main__":
    raise SystemExit(0 if verify() else 1)
