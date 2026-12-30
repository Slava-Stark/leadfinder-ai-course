"""Windows launcher for the local LeadFinder instance."""
import http.client
import json
import os
import socket
import threading
import time

import uvicorn

HOST = "127.0.0.1"
PORT = 8765


def ready():
    conn = http.client.HTTPConnection(HOST, PORT, timeout=1)
    try:
        conn.request("GET", "/health")
        res = conn.getresponse()
        if res.status != 200 or json.loads(res.read(1024)).get("ok") is not True:
            return False
        conn.close()
        conn.request("GET", "/")
        res = conn.getresponse()
        return res.status == 200 and b"<title>LeadFinder AI" in res.read(8192)
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return False
    finally:
        conn.close()


def open_site():
    url = f"http://{HOST}:{PORT}/"
    print("Сайт готов.", url, flush=True)
    try:
        os.startfile(url)
    except OSError:
        print("Откройте ссылку выше в браузере.")


def wait_and_open(server):
    for _ in range(150):
        if server.should_exit:
            return
        if server.started and ready():
            open_site()
            return
        time.sleep(0.2)
    print("Сайт не ответил вовремя. Проверьте сообщения сервера.")


def main():
    if ready():
        open_site()
        return 0
    with socket.socket() as sock:
        sock.settimeout(1)
        if sock.connect_ex((HOST, PORT)) == 0:
            print(f"Порт {PORT} уже занят. Если сайт запускается, подождите несколько секунд и повторите.")
            return 1
    print("Запускаю LeadFinder. Оставьте это окно открытым. Для остановки нажмите Ctrl+C.", flush=True)
    server = uvicorn.Server(uvicorn.Config("app:app", host=HOST, port=PORT))
    threading.Thread(target=wait_and_open, args=(server,), daemon=True).start()
    server.run()
    return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())
