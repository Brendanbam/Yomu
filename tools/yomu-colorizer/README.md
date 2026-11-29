# Yomu colorizer

Colors black-and-white manga pages on a home PC for Yomu's reader (**Settings → Reader → Colorize**), after the
art of the manga's anime. Series without an anime are left black and white.

The colorizer finds the manga's anime on [AniList](https://anilist.co) and keeps its episode screenshots, banner,
trailer thumbnail, cover and main cast as references. Pages are colored after them with
[Cobra](https://github.com/zhuang2002/Cobra) (Apache-2.0); `cobra_colorizer.py` is adapted from its demo. Setup clones
Cobra and downloads its weights; neither is kept in this repository. It needs an NVIDIA GPU with about 10 GB of
memory free while a page colors.

## Install (Windows)

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/Brendanbam/Yomu/main/tools/yomu-colorizer/setup.ps1 | iex
```

It installs Python and Git if they're missing, PyTorch with CUDA, Cobra, a firewall rule for port 8746 on private
networks, and a Startup shortcut so it runs hidden at login. At the end it colors a test page and prints the address
to enter in Yomu. Run it again to update.

## Resources

- The models load when a page arrives (a few seconds) and unload after 5 minutes without pages, so an idle
  colorizer holds no GPU memory.
- It runs at below-normal priority on half the CPU, and pauses briefly after every step so the desktop stays
  responsive while a page colors.
- Files live in `%LOCALAPPDATA%\YomuColorizer` (about 11 GB: PyTorch and Cobra's weights). Pages are colored in
  memory and never saved on the PC. Anime art is kept per series in `references`, capped at 150 MB, and
  `colorizer.log` at 2 MB.

## API

- `GET /health`: `{"ok": true, "device": "<GPU name>", "anime": true, "loaded": false}`, where `anime` says whether
  pages can be colored and `loaded` whether the models are in GPU memory.
- `POST /colorize?title=<manga title>` with the image as the body. `X-Colorized` says what happened: `anime` with the
  colored page as JPEG, or the page back untouched with `color` (it already was) or `none` (the series has no anime).
