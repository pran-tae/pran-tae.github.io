// Live "Currently jamming" relay: holds the Spotify secrets and returns only
// the current (or last played) track to the site, as small public JSON.
// Secrets (wrangler secret put): SPOTIFY_CLIENT_ID, SPOTIFY_CLIENT_SECRET, SPOTIFY_REFRESH_TOKEN

const ALLOWED_ORIGINS = [
  "https://pran-tae.github.io",
  "http://localhost:8000",
  "http://127.0.0.1:8000",
];
const CACHE_SECONDS = 20; // all visitors share one Spotify call per 20s

let token = null; // { value, expires } survives between requests on a warm isolate

async function accessToken(env) {
  if (token && token.expires > Date.now() + 60_000) return token.value;
  const res = await fetch("https://accounts.spotify.com/api/token", {
    method: "POST",
    headers: {
      Authorization: "Basic " + btoa(`${env.SPOTIFY_CLIENT_ID}:${env.SPOTIFY_CLIENT_SECRET}`),
      "Content-Type": "application/x-www-form-urlencoded",
    },
    body: new URLSearchParams({ grant_type: "refresh_token", refresh_token: env.SPOTIFY_REFRESH_TOKEN }),
  });
  if (!res.ok) throw new Error("token " + res.status);
  const data = await res.json();
  token = { value: data.access_token, expires: Date.now() + data.expires_in * 1000 };
  return token.value;
}

function shape(track, playing) {
  const images = (track.album && track.album.images) || [];
  return {
    name: track.name,
    artist: (track.artists || []).map((a) => a.name).join(", "),
    image: images.length ? images[0].url : null, // largest first
    playing,
  };
}

async function latest(env) {
  const auth = { Authorization: "Bearer " + (await accessToken(env)) };
  const now = await fetch("https://api.spotify.com/v1/me/player/currently-playing?additional_types=track", { headers: auth });
  if (now.status === 200) {
    const data = await now.json();
    if (data.item && data.item.type === "track") return shape(data.item, !!data.is_playing);
  }
  const recent = await fetch("https://api.spotify.com/v1/me/player/recently-played?limit=1", { headers: auth });
  if (!recent.ok) throw new Error("recent " + recent.status);
  const items = (await recent.json()).items || [];
  return items.length ? shape(items[0].track, false) : null;
}

export default {
  async fetch(request, env, ctx) {
    const origin = request.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": ALLOWED_ORIGINS.includes(origin) ? origin : ALLOWED_ORIGINS[0],
      "Access-Control-Allow-Methods": "GET, OPTIONS",
      Vary: "Origin",
    };
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    if (request.method !== "GET") return new Response("Method not allowed", { status: 405, headers: cors });

    const cache = caches.default;
    const key = new Request(new URL("/now", request.url).toString());
    let res = await cache.match(key);
    if (!res) {
      try {
        const track = await latest(env);
        res = new Response(JSON.stringify(track), {
          headers: { "Content-Type": "application/json", "Cache-Control": `public, max-age=${CACHE_SECONDS}` },
        });
        ctx.waitUntil(cache.put(key, res.clone()));
      } catch (e) {
        return new Response(JSON.stringify({ error: "unavailable" }), {
          status: 502,
          headers: { ...cors, "Content-Type": "application/json", "Cache-Control": "no-store" },
        });
      }
    }
    const out = new Response(res.body, res);
    for (const [k, v] of Object.entries(cors)) out.headers.set(k, v);
    return out;
  },
};
