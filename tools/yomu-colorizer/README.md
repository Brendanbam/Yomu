# Yomu colorizer

Colors black-and-white manga pages on a home PC for Yomu's reader (**Settings → Reader → Colorize**).

When the manga has an anime, pages are colored after the anime's cover and character art from
[AniList](https://anilist.co) with [Cobra](https://github.com/zhuang2002/Cobra) (Apache-2.0); `cobra_colorizer.py` is
adapted from its demo. Other series use [manga-colorization-v2](https://github.com/qweasdd/manga-colorization-v2).
Setup clones both and downloads their weights; neither is kept in this repository. Cobra needs an NVIDIA GPU.

## Install (Windows)

In PowerShell:

```powershell
irm https://raw.githubusercontent.com/Brendanbam/Yomu/main/tools/yomu-colorizer/setup.ps1 | iex
```

It installs Python and Git if they're missing, PyTorch (CUDA when an NVIDIA GPU is present), the model, a
firewall rule for port 8746 on private networks, and a Startup shortcut so it runs hidden at login. At the end
it prints the address to enter in Yomu. Run it again to update.

Files live in `%LOCALAPPDATA%\YomuColorizer` (about 11 GB: PyTorch and Cobra's weights). Pages are colored in
memory and never saved on the PC. Anime art is kept per series in `references`, capped at 150 MB, and
`colorizer.log` at 2 MB.

## API

- `GET /health`: `{"ok": true, "device": "<GPU name or CPU>", "anime": true}`, where `anime` says whether
  anime-reference coloring is on.
- `POST /colorize?title=<manga title>` with the image as the body: the colored page as JPEG, with `X-Colorized` set
  to `anime` or `generic`. Pages that are already in color come back unchanged with `X-Colorized: false`.
