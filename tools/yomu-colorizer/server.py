"""Colors black-and-white manga pages for Yomu's reader.

Yomu POSTs a page image to /colorize?title=<manga title> and gets a JPEG back. When the manga has an anime, the page
is colored after the anime's art with Cobra (cobra_colorizer.py); otherwise with manga-colorization-v2
(https://github.com/qweasdd/manga-colorization-v2). setup.ps1 clones both next to this file. Both work at a lower
resolution than the page, so their colors are laid over the page with whichever lightness is darker: the page's
keeps line art and lettering as sharp as the original, the model's keeps colored areas from washing out.
"""

import argparse
import json
import logging
import os
import sys
import threading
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
import torch  # noqa: E402
from PIL import Image  # noqa: E402

from anime_references import AnimeReferences  # noqa: E402

MODEL_DIR = HERE / "manga-colorization-v2"
LOG_FILE = HERE / "colorizer.log"

# The model was trained at this width; wider is slower and not more accurate
MODEL_WIDTH = 576
# Pages whose average saturation is above this are already in color and are sent back untouched
COLOR_PAGE_SATURATION = 28
MAX_UPLOAD_BYTES = 40 * 1024 * 1024

log = logging.getLogger("yomu-colorizer")


class Colorizer:
    def __init__(self):
        # Both models load files from paths relative to their own folders: manga-colorization-v2 while loading,
        # Cobra on every page, so Cobra's folder is the one left current
        os.chdir(MODEL_DIR)
        sys.path.insert(0, str(MODEL_DIR))
        from colorizator import MangaColorizator

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.generic = MangaColorizator(self.device, generator_path="networks/generator.zip")
        self.device_name = torch.cuda.get_device_name(0) if self.device == "cuda" else "CPU"

        self.cobra = None
        if self.device == "cuda":
            try:
                from cobra_colorizer import COBRA_DIR, CobraColorizer

                os.chdir(COBRA_DIR)
                self.cobra = CobraColorizer()
            except Exception:
                log.exception("Couldn't load Cobra; pages are colored without anime references")
        self.references = AnimeReferences(HERE / "references")
        self.lock = threading.Lock()
        log.info("Models loaded on %s (anime references %s)", self.device_name, "on" if self.cobra else "off")

    def colorize(self, data: bytes, title: str) -> tuple[bytes, str | None]:
        """Returns the colored page as JPEG and what colored it: "anime", "generic", or None if it was in color."""
        page = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if page is None:
            raise ValueError("Not an image")

        hsv = cv2.cvtColor(page, cv2.COLOR_BGR2HSV)
        if hsv[:, :, 1].mean() > COLOR_PAGE_SATURATION:
            return data, None

        gray = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
        found = self.references.for_title(title) if self.cobra and title else None
        colored = None
        with self.lock:
            if found:
                anime_id, images = found
                try:
                    colored = self.cobra.colorize(Image.fromarray(gray), anime_id, images)
                    method = "anime"
                except Exception:
                    # Most likely the GPU ran out of memory on an unusually large page
                    log.exception("Cobra failed on a page of %r; using the basic colorizer", title)
                    torch.cuda.empty_cache()
            if colored is None:
                self.generic.set_image(cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB), MODEL_WIDTH, True, 25)
                colored = (np.clip(self.generic.colorize(), 0, 1) * 255).astype(np.uint8)
                method = "generic"

        colored = cv2.resize(colored, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_CUBIC)
        ycrcb = cv2.cvtColor(cv2.cvtColor(colored, cv2.COLOR_RGB2BGR), cv2.COLOR_BGR2YCrCb)
        ycrcb[:, :, 0] = np.minimum(ycrcb[:, :, 0], gray)
        result = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)

        ok, encoded = cv2.imencode(".jpg", result, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise ValueError("Couldn't encode the page")
        return encoded.tobytes(), method


def make_handler(colorizer: Colorizer):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if urlparse(self.path).path.rstrip("/") in ("", "/health"):
                body = {"ok": True, "device": colorizer.device_name, "anime": colorizer.cobra is not None}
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
                result, method = colorizer.colorize(self.rfile.read(length), title)
            except ValueError as e:
                self.send_json(400, {"error": str(e)})
                return
            except Exception:
                log.exception("Colorizing failed")
                self.send_json(500, {"error": "Colorizing failed"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg" if method else "application/octet-stream")
            self.send_header("X-Colorized", method or "false")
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
    colorizer = Colorizer()
    server = ThreadingHTTPServer(("0.0.0.0", args.port), make_handler(colorizer))
    log.info("Yomu colorizer listening on port %d", args.port)
    server.serve_forever()


if __name__ == "__main__":
    main()
