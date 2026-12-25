import threading
import time
import webbrowser

import uvicorn

from backend.config import HOST, PORT


def _open_browser_when_ready() -> None:
    time.sleep(1.5)
    webbrowser.open(f"http://{HOST}:{PORT}")


if __name__ == "__main__":
    print("=" * 56)
    print("  FindFace Lokal - Deteksi & Sortir Foto Wajah Instansi")
    print(f"  Buka di browser: http://{HOST}:{PORT}")
    print("  Tekan CTRL+C untuk menghentikan aplikasi.")
    print("=" * 56)
    threading.Thread(target=_open_browser_when_ready, daemon=True).start()
    uvicorn.run("backend.main:app", host=HOST, port=PORT, log_level="info")
