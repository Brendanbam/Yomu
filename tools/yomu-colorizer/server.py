"""Colors black-and-white manga pages for Yomu's reader, after the art of the manga's anime.

Yomu POSTs a page image to /colorize?title=<manga title>. When the manga has an anime on AniList, the page is colored
after the anime's episode screenshots and key art with Cobra (cobra_colorizer.py), which setup.ps1 installs next to
this file. Pages of series without an anime, and pages already in color, are sent back untouched.

The models load when a page arrives and unload after IDLE_UNLOAD of no pages, so the colorizer holds no GPU memory
while it isn't used.
"""

import argparse
import gc
import json
import logging
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
# Model downloads stay in this folder, so deleting it removes everything
os.environ.setdefault("HF_HOME", str(HERE / "hf"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from anime_references import AnimeReferences  # noqa: E402

LOG_FILE = HERE / "colorizer.log"
IDLE_UNLOAD = 5 * 60
# Pages whose average saturation is above this are already in color and are sent back untouched
COLOR_PAGE_SATURATION = 28
# Cobra's colors come out a little pale; this much more chroma brings them closer to the anime's
CHROMA_GAIN = 1.2
MAX_UPLOAD_BYTES = 40 * 1024 * 1024

log = logging.getLogger("yomu-colorizer")


def gpu_name() -> str | None:
    """The NVIDIA GPU's name, found without starting CUDA, which would hold GPU memory for good."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    name = result.stdout.strip().splitlines()
    return name[0] if result.returncode == 0 and name else None


class Colorizer:
    def __init__(self):
        self.references = AnimeReferences(HERE / "references")
        self.device_name = gpu_name()
        self.lock = threading.Lock()
        self.cobra = None
        self.load_failed = False
        self.last_used = 0.0
        threading.Thread(target=self.unload_when_idle, daemon=True).start()

    @property
    def available(self) -> bool:
        return self.device_name is not None and not self.load_failed

    def colorize(self, data: bytes, title: str) -> tuple[bytes, str]:
        """Returns the page and what happened to it: "anime" if colored, "color" if it already was, or "none" if the
        series has no anime to color it after."""
        page = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if page is None:
            raise ValueError("Not an image")
        if cv2.cvtColor(page, cv2.COLOR_BGR2HSV)[:, :, 1].mean() > COLOR_PAGE_SATURATION:
            return data, "color"

        found = self.references.for_title(title) if title and self.available else None
        if not found:
            return data, "none"
        anime_id, images = found

        gray = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
        with self.lock:
            cobra = self.load()
            if cobra is None:
                return data, "none"
            colored = cobra.colorize(Image.fromarray(gray), anime_id, images)
            self.last_used = time.monotonic()

        colored = cv2.resize(colored, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_CUBIC)
        ycrcb = cv2.cvtColor(cv2.cvtColor(colored, cv2.COLOR_RGB2BGR), cv2.COLOR_BGR2YCrCb).astype(np.float32)
        # The darker of the two keeps the page's line art and lettering sharp, and colored areas from washing out
        ycrcb[:, :, 0] = np.minimum(ycrcb[:, :, 0], gray)
        ycrcb[:, :, 1:] = 128 + (ycrcb[:, :, 1:] - 128) * CHROMA_GAIN
        result = cv2.cvtColor(np.clip(ycrcb, 0, 255).astype(np.uint8), cv2.COLOR_YCrCb2BGR)

        ok, encoded = cv2.imencode(".jpg", result, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise ValueError("Couldn't encode the page")
        return encoded.tobytes(), "anime"

    def load(self):
        """Cobra, loaded if it isn't. Called with the lock held."""
        if self.cobra is None and not self.load_failed:
            try:
                from cobra_colorizer import COBRA_DIR, CobraColorizer

                # Cobra loads its prompt embeddings from a path relative to its folder on every page
                os.chdir(COBRA_DIR)
                started = time.monotonic()
                self.cobra = CobraColorizer()
                log.info("Loaded Cobra on %s in %.1f s", self.device_name, time.monotonic() - started)
            except Exception:
                self.load_failed = True
                log.exception("Couldn't load Cobra; pages are sent back uncolored")
        return self.cobra

    def unload_when_idle(self):
        while True:
            time.sleep(30)
            with self.lock:
                if self.cobra is not None and time.monotonic() - self.last_used > IDLE_UNLOAD:
                    import torch

                    self.cobra = None
                    gc.collect()
                    torch.cuda.empty_cache()
                    log.info("Unloaded Cobra after %d minutes without pages", IDLE_UNLOAD // 60)


def make_handler(colorizer: Colorizer):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if urlparse(self.path).path.rstrip("/") in ("", "/health"):
                body = {
                    "ok": True,
                    "device": colorizer.device_name or "no NVIDIA GPU",
                    "anime": colorizer.available,
                    "loaded": colorizer.cobra is not None,
                }
                self.send_json(200, body)
            else:
                self.send_json(404, {"error": "Not found"})

        def do_POST(self):
            url = urlparse(self.path)
            if url.path.rstrip("/") != "/colorize":
                self.send_json(404, {"error": "Not found"})
                return
            title = parse_qs(url.query).get("title", [""])[0]
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MAX_UPLOAD_BYTES:
                self.send_json(413, {"error": "Missing or too large image"})
                return
            try:
                result, outcome = colorizer.colorize(self.rfile.read(length), title)
            except ValueError as e:
                self.send_json(400, {"error": str(e)})
                return
            except Exception:
                log.exception("Colorizing a page of %r failed", title)
                self.send_json(500, {"error": "Colorizing failed"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg" if outcome == "anime" else "application/octet-stream")
            self.send_header("X-Colorized", outcome)
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def send_json(self, status: int, body: dict):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format, *args):
            log.info("%s %s", self.address_string(), format % args)

    return Handler


def run_in_background():
    """Below normal priority and on half the CPU, so the rest of the PC stays responsive while pages color."""
    if sys.platform == "win32":
        import ctypes

        below_normal = 0x4000
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), below_normal)
    import torch

    torch.set_num_threads(max(1, (os.cpu_count() or 2) // 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8746)
    args = parser.parse_args()

    # Pages are never written to disk; the log is the only thing that grows, so it's capped at 2 MB (two 1 MB files)
    handlers = [RotatingFileHandler(LOG_FILE, maxBytes=1024 * 1024, backupCount=1, encoding="utf-8")]
    # pythonw, used to run it hidden at login, has no console
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", handlers=handlers)
    run_in_background()
    colorizer = Colorizer()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(colorizer))
    log.info("Yomu colorizer listening on port %d (GPU: %s)", args.port, colorizer.device_name)
    server.serve_forever()


if __name__ == "__main__":
    main()
