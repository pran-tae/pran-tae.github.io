#!/usr/bin/env python3
"""Refresh the Recent flicks shelf (Letterboxd) and Currently jamming deck
(Spotify Web API) in index.html. Safe by design: any fetch failure leaves the
current content in place and exits 0."""

import base64
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.join(os.path.dirname(__file__), "..")
INDEX = os.path.join(ROOT, "index.html")
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) term-site-feed-refresh"

SHELF_SIZE = 8


def fetch(url, binary=False, headers=None, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        detail = e.read()[:200].decode("utf-8", "replace")
        raise RuntimeError(f"HTTP {e.code} from {url.split('?')[0]}: {detail}") from None
    return data if binary else data.decode("utf-8", "replace")


def stars(rating):
    r = float(rating)
    return "★" * int(r) + ("½" if r % 1 else "")


def replace_block(text, start_marker, end_marker, new_inner):
    pattern = re.compile(re.escape(start_marker) + r".*?" + re.escape(end_marker), re.S)
    if not pattern.search(text):
        raise RuntimeError(f"marker {start_marker} not found")
    return pattern.sub(start_marker + new_inner + end_marker, text)


def refresh_flicks(index):
    """Films by rating date, via a real browser (the sort pages 403 plain HTTP)."""
    helper = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_rated.mjs")
    out = subprocess.run(["node", helper], capture_output=True, text=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError("letterboxd browser fetch failed: " + out.stderr.strip()[:300])
    films = []
    for item in json.loads(out.stdout):
        title = re.sub(r"\s*\(\d{4}\)$", "", html.unescape(item["name"]))
        films.append({
            "slug": item["slug"],
            "title": title,
            "stars": stars(item["rating"] / 2) if item.get("rating") else "",
        })
        if len(films) == SHELF_SIZE:
            break
    if not films:
        raise RuntimeError("no films in the rated-date list")

    lines = []
    for n, f in enumerate(films):
        film_page = fetch(f"https://letterboxd.com/film/{f['slug']}/")
        m = re.search(r'"image":"(https://a\.ltrbxd\.com/resized/[^"]+)"', film_page)
        if not m:
            raise RuntimeError(f"no poster for {f['slug']}")
        data = fetch(m.group(1), binary=True)
        path = f"assets/posters/p{n + 1}.jpg"
        with open(os.path.join(ROOT, path), "wb") as fh:
            fh.write(data)
        path += "?v=" + hashlib.md5(data).hexdigest()[:8]
        t = html.escape(f["title"], quote=True)
        link = f"https://letterboxd.com/film/{f['slug']}/"  # the film page; per-user pages exist only for diary entries
        lines.append(
            f'        <a class="case" style="--n:{n};--z:{SHELF_SIZE - n}" href="{link}" '
            f'data-title="{t}" data-stars="{f["stars"]}" target="_blank" rel="noopener">'
            f'<img src="{path}" alt="{t} poster"></a>'
        )
    return replace_block(index, "<!-- SHELF:START -->", "<!-- SHELF:END -->", "\n" + "\n".join(lines) + "\n")


def spotify_token():
    cid = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
    secret = os.environ.get("SPOTIFY_CLIENT_SECRET", "").strip()
    refresh = os.environ.get("SPOTIFY_REFRESH_TOKEN", "").strip()
    if not (cid and secret and refresh):
        return None
    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    body = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": refresh}).encode()
    resp = json.loads(fetch("https://accounts.spotify.com/api/token", data=body, headers={
        "Authorization": f"Basic {basic}",
        "Content-Type": "application/x-www-form-urlencoded",
    }))
    return resp["access_token"]


def latest_track(token):
    """What's playing right now, else the most recently played track."""
    auth = {"Authorization": f"Bearer {token}"}
    now = fetch("https://api.spotify.com/v1/me/player/currently-playing?additional_types=track", headers=auth)
    if now.strip():  # 204 No Content when nothing is playing
        item = json.loads(now).get("item")
        if item and item.get("type") == "track":
            return item
    recent = json.loads(fetch("https://api.spotify.com/v1/me/player/recently-played?limit=1", headers=auth))
    items = recent.get("items") or []
    return items[0]["track"] if items else None


def refresh_jams(index):
    token = spotify_token()
    if not token:
        print("jams: SPOTIFY_* secrets not set, leaving deck unchanged")
        return index
    t = latest_track(token)
    if not t:
        print("jams: nothing played yet, leaving deck unchanged")
        return index
    name = html.escape(t["name"], quote=True)
    artist = html.escape(", ".join(a["name"] for a in t.get("artists", [])), quote=True)
    label_tag = re.compile(r'<div class="disc-label[^"]*" style="background-image:[^"]*">')
    images = [i["url"] for i in t.get("album", {}).get("images", []) if i.get("url")]
    if images:
        art = fetch(images[0], binary=True)  # Spotify lists the largest first
        with open(os.path.join(ROOT, "assets/album.jpg"), "wb") as fh:
            fh.write(art)
        v = hashlib.md5(art).hexdigest()[:8]
        index = label_tag.sub(
            f'<div class="disc-label" style="background-image:url(\'assets/album.jpg?v={v}\')">', index)
    else:
        # no artwork for this track: fall back to the imprint label
        index = label_tag.sub('<div class="disc-label default" style="background-image:none">', index)

    index = replace_block(
        index, "<!-- JAM:START -->", "<!-- JAM:END -->",
        f'\n          <p class="track">{name}</p>\n          <p class="artist">{artist}</p>\n',
    )
    return index


def main():
    with open(INDEX) as f:
        index = f.read()
    for job in (refresh_flicks, refresh_jams):
        try:
            index = job(index)
            print(f"{job.__name__}: ok")
        except Exception as e:  # keep the site alive over feed hiccups
            print(f"{job.__name__}: skipped ({e})", file=sys.stderr)
    with open(INDEX, "w") as f:
        f.write(index)


if __name__ == "__main__":
    main()
