import os
import socket
import sys
import threading
import time
import webbrowser

import uvicorn

from backend.config import HOST, PORT
from backend.database import get_setting, init_db


def _detect_primary_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return ""


def _open_browser_when_ready() -> None:
    time.sleep(1.5)
    webbrowser.open(f"http://127.0.0.1:{PORT}")


if __name__ == "__main__":
    init_db()
    allow_lan = get_setting("allow_lan_access", "0") == "1"
    bind_host = "0.0.0.0" if allow_lan else HOST
    os.environ["FINDFACE_BOUND_HOST"] = bind_host

    no_browser = "--no-browser" in sys.argv
    print("=" * 60)
    print("  FindFace Lokal - Deteksi, Kurasi & Sortir Foto Wajah")
    print(f"  Akses di laptop ini : http://127.0.0.1:{PORT}")
    if allow_lan:
        lan_ip = _detect_primary_lan_ip()
        if lan_ip:
            print(f"  Akses Wi-Fi / LAN   : http://{lan_ip}:{PORT}")
        else:
            print(f"  Akses Wi-Fi / LAN   : Aktif (0.0.0.0:{PORT})")
    else:
        print("  Mode Jaringan       : Hanya laptop ini (127.0.0.1)")
    print("  Tekan CTRL+C untuk menghentikan aplikasi.")
    print("=" * 60)
    if not no_browser:
        threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    uvicorn.run("backend.main:app", host=bind_host, port=PORT, log_level="info")
