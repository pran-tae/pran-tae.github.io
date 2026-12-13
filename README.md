# pran-tae.github.io

My personal site

- `index.html` - the site.
- `scripts/refresh_feeds.py` - rewrites the "Recent flicks" shelf from my
  Letterboxd and the "Currently jamming" deck from the Spotify Web API,
  downloading poster and album art into `assets/`.
- `scripts/spotify_auth.py` - one-time local helper that prints the Spotify
  refresh token the workflow needs (`SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET`,
  `SPOTIFY_REFRESH_TOKEN` repo secrets).
- `worker/` - Cloudflare Worker that relays my current Spotify track to the
  page (which polls it every 45s), keeping the Spotify secrets server-side.
  Deploy with `npx wrangler deploy` from `worker/`, after
  `npx wrangler secret put` for the same three `SPOTIFY_*` values.
- `.github/workflows/refresh-feeds.yml` — runs that script daily (and on demand
  from the Actions tab).
