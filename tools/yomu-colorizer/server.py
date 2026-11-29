"""Colors black-and-white manga pages for Yomu's reader.

Yomu POSTs a page image to /colorize and gets a JPEG back. The model is manga-colorization-v2
(https://github.com/qweasdd/manga-colorization-v2), which setup.ps1 clones next to this file. Its output is
lower resolution than the page, so only its colors are used: they're laid over the page's own lightness,
which keeps line art and lettering as sharp as the original.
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

import cv2
import numpy as np
import torch

HERE = Path(__file__).resolve().parent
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
        # The model's code loads its denoiser weights from a path relative to its own folder
        os.chdir(MODEL_DIR)
        sys.path.insert(0, str(MODEL_DIR))
        from colorizator import MangaColorizator

        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = MangaColorizator(self.device, generator_path="networks/generator.zip")
        self.lock = threading.Lock()
        name = torch.cuda.get_device_name(0) if self.device == "cuda" else "CPU"
        log.info("Model loaded on %s", name)
        self.device_name = name

    def colorize(self, data: bytes) -> tuple[bytes, bool]:
        """Returns the colored page as JPEG, and whether it was colored at all."""
        page = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if page is None:
            raise ValueError("Not an image")

        hsv = cv2.cvtColor(page, cv2.COLOR_BGR2HSV)
        if hsv[:, :, 1].mean() > COLOR_PAGE_SATURATION:
            return data, False

        gray = cv2.cvtColor(page, cv2.COLOR_BGR2GRAY)
        rgb = cv2.cvtColor(gray, cv2.COLOR_GRAY2RGB)
        with self.lock:
            self.model.set_image(rgb, MODEL_WIDTH, apply_denoise=True, denoise_sigma=25)
            colored = self.model.colorize()

        colored = (np.clip(colored, 0, 1) * 255).astype(np.uint8)
        colored = cv2.resize(colored, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_CUBIC)
        ycrcb = cv2.cvtColor(cv2.cvtColor(colored, cv2.COLOR_RGB2BGR), cv2.COLOR_BGR2YCrCb)
        ycrcb[:, :, 0] = gray
        result = cv2.cvtColor(ycrcb, cv2.COLOR_YCrCb2BGR)

        ok, encoded = cv2.imencode(".jpg", result, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not ok:
            raise ValueError("Couldn't encode the page")
        return encoded.tobytes(), True


def make_handler(colorizer: Colorizer):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.rstrip("/") in ("", "/health"):
                self.send_json(200, {"ok": True, "device": colorizer.device_name})
            else:
                self.send_json(404, {"error": "Not found"})

        def do_POST(self):
            if self.path.rstrip("/") != "/colorize":
                self.send_json(404, {"error": "Not found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MAX_UPLOAD_BYTES:
                self.send_json(413, {"error": "Missing or too large image"})
                return
            try:
                result, colored = colorizer.colorize(self.rfile.read(length))
            except ValueError as e:
                self.send_json(400, {"error": str(e)})
                return
            except Exception:
                log.exception("Colorizing failed")
                self.send_json(500, {"error": "Colorizing failed"})
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg" if colored else "application/octet-stream")
            self.send_header("X-Colorized", "true" if colored else "false")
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
