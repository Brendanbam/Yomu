"""Finds the anime adapted from a manga on AniList and keeps its official art as color references."""

import json
import logging
import re
import shutil
import threading
import urllib.error
import urllib.request
from pathlib import Path

ANILIST = "https://graphql.anilist.co"
USER_AGENT = "YomuColorizer/1.0"
# Episode screenshots and key art carry the anime's palette in whole scenes, which is what Cobra transfers well;
# character portraits are small and mostly face, so only the main cast is kept for who's who
MAX_EPISODES = 16
MAX_CHARACTERS = 8
# Bumped when the kind of art kept changes, so series already cached are fetched again
ART_VERSION = 3
# The art of a handful of series is a few MB; past this the least recently used series are dropped
MAX_CACHE_BYTES = 150 * 1024 * 1024

ADAPTATION_QUERY = """
query ($search: String) {
  Media(search: $search, type: MANGA) {
    title { romaji english native }
    synonyms
    relations {
      edges {
        relationType
        node { id type format popularity }
      }
    }
  }
}
"""

ART_QUERY = """
query ($id: Int, $perPage: Int) {
  Media(id: $id, type: ANIME) {
    coverImage { extraLarge }
    bannerImage
    trailer { id site }
    streamingEpisodes { thumbnail }
    characters(sort: [ROLE, RELEVANCE, ID], perPage: $perPage) {
      nodes { image { large } }
    }
  }
}
"""

log = logging.getLogger("yomu-colorizer")


def clean_title(title: str) -> str:
    """Drops tags like "(Color)" or "[Official]" that sources add to titles."""
    return re.sub(r"\s+", " ", re.sub(r"[(\[{].*?[)\]}]", " ", title)).strip()


def same_title(a: str, b: str) -> bool:
    """Whether two titles name the same work, ignoring case, punctuation and a short subtitle."""
    a, b = ("".join(c for c in t.casefold() if c.isalnum()) for t in (a, b))
    if not a or not b:
        return False
    shorter, longer = sorted((a, b), key=len)
    return shorter in longer and len(shorter) >= 0.7 * len(longer)


class AnimeReferences:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.index_file = cache_dir / "titles.json"
        self.lock = threading.Lock()
        cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            self.titles = json.loads(self.index_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.titles = {}
        for stale in cache_dir.iterdir():
            if stale.is_dir() and not stale.name.endswith(f"-v{ART_VERSION}"):
                shutil.rmtree(stale, ignore_errors=True)

    def for_title(self, title: str) -> tuple[int, list[Path]] | None:
        """The anime's id and art for the manga called [title], or None when it has no anime."""
        key = clean_title(title).lower()
        if not key:
            return None
        with self.lock:
            if key not in self.titles:
                try:
                    self.titles[key] = self.find_adaptation(clean_title(title))
                except OSError as e:
                    log.warning("AniList lookup for %r failed: %s", title, e)
                    return None
                self.index_file.write_text(json.dumps(self.titles), encoding="utf-8")
            anime_id = self.titles[key]
            if anime_id is None:
                return None
            folder = self.cache_dir / f"{anime_id}-v{ART_VERSION}"
            if not folder.exists():
                try:
                    self.download_art(anime_id, folder)
                except OSError as e:
                    log.warning("Downloading art for anime %d failed: %s", anime_id, e)
                    shutil.rmtree(folder, ignore_errors=True)
                    return None
                self.trim()
            folder.touch()
            images = sorted(folder.glob("*.jpg"))
            return (anime_id, images) if images else None

    def find_adaptation(self, title: str) -> int | None:
        data = self.query(ADAPTATION_QUERY, {"search": title})
        media = data.get("Media")
        # AniList's search answers with its closest match, which may be another series
        names = list(((media or {}).get("title") or {}).values()) + ((media or {}).get("synonyms") or [])
        if not media or not any(name and same_title(title, name) for name in names):
            log.info("No manga on AniList called %r", title)
            return None
        adaptations = [
            edge["node"] for edge in media["relations"]["edges"]
            if edge["relationType"] == "ADAPTATION" and edge["node"]["type"] == "ANIME"
        ]
        if not adaptations:
            log.info("%r has no anime", title)
            return None
        anime = max(adaptations, key=lambda node: node.get("popularity") or 0)
        log.info("%r is anime %d", title, anime["id"])
        return anime["id"]

    def download_art(self, anime_id: int, folder: Path):
        data = self.query(ART_QUERY, {"id": anime_id, "perPage": MAX_CHARACTERS})["Media"]
        episodes = [e["thumbnail"] for e in data.get("streamingEpisodes") or [] if e.get("thumbnail")]
        if len(episodes) > MAX_EPISODES:
            step = len(episodes) / MAX_EPISODES
            episodes = [episodes[int(i * step)] for i in range(MAX_EPISODES)]
        urls = [data["coverImage"]["extraLarge"], data.get("bannerImage")] + episodes
        trailer = data.get("trailer") or {}
        if trailer.get("site") == "youtube":
            urls.append(f"https://i.ytimg.com/vi/{trailer['id']}/maxresdefault.jpg")
        # Skipping AniList's placeholder for characters without art
        characters = [node["image"]["large"] for node in data["characters"]["nodes"]]
        urls += [url for url in characters if url and "/default.jpg" not in url]
        urls = [url for url in urls if url]

        temp = folder.with_suffix(".partial")
        shutil.rmtree(temp, ignore_errors=True)
        temp.mkdir()
        for i, url in enumerate(urls):
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    (temp / f"{i:02d}.jpg").write_bytes(response.read())
            except OSError as e:
                log.warning("Skipping art %s: %s", url, e)
        if not any(temp.iterdir()):
            raise OSError(f"None of the art for anime {anime_id} downloaded")
        temp.rename(folder)

    def trim(self):
        folders = [f for f in self.cache_dir.iterdir() if f.is_dir()]
        sizes = {f: sum(p.stat().st_size for p in f.iterdir()) for f in folders}
        total = sum(sizes.values())
        for folder in sorted(folders, key=lambda f: f.stat().st_mtime):
            if total <= MAX_CACHE_BYTES:
                break
            total -= sizes[folder]
            shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def query(query: str, variables: dict) -> dict:
        body = json.dumps({"query": query, "variables": variables}).encode()
        request = urllib.request.Request(
            ANILIST,
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                result = json.loads(response.read())
        except urllib.error.HTTPError as e:
            # AniList answers 404 when nothing matches the search
            if e.code == 404:
                return {}
            raise
        return result.get("data") or {}
