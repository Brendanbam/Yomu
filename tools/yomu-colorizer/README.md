# Yomu colorizer

Colors black-and-white manga pages on a home PC for Yomu's reader (**Settings → Reader → Colorize**).

The model is [manga-colorization-v2](https://github.com/qweasdd/manga-colorization-v2). Setup clones it and
downloads its weights; nothing from it is kept in this repository.

## Install (Windows)

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/Brendanbam/Yomu/main/tools/yomu-colorizer/setup.ps1 | iex
```

It installs Python and Git if they're missing, PyTorch (CUDA when an NVIDIA GPU is present), the model, a
firewall rule for port 8746 on private networks, and a Startup shortcut so it runs hidden at login. At the end
it prints the address to enter in Yomu. Run it again to update.

Files live in `%LOCALAPPDATA%\YomuColorizer` (about 3 GB, nearly all of it PyTorch). Pages are colored in memory
and never saved on the PC; the only file that grows is `colorizer.log`, which is capped at 2 MB.

## API

- `GET /health`: `{"ok": true, "device": "<GPU name or CPU>"}`
- `POST /colorize` with the image as the body: the colored page as JPEG. Pages that are already in color come
  back unchanged with `X-Colorized: false`.
