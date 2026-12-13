#!/usr/bin/env python3
"""One-time helper: sign in to Spotify and print a refresh token for the
refresh-feeds workflow.

1. Create an app at https://developer.spotify.com/dashboard and add the
   redirect URI  http://127.0.0.1:8888/callback  (Web API).
2. Run:  SPOTIFY_CLIENT_ID=... SPOTIFY_CLIENT_SECRET=... python3 scripts/spotify_auth.py
3. Approve in the browser, then store the printed token as the
   SPOTIFY_REFRESH_TOKEN repo secret (with the client id and secret).
"""

import base64
import http.server
import json
import os
import secrets
import sys
import urllib.parse
import urllib.request
import webbrowser

REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "user-read-recently-played user-read-currently-playing"


def main():
    cid = os.environ.get("SPOTIFY_CLIENT_ID") or input("Client ID: ").strip()
    secret = os.environ.get("SPOTIFY_CLIENT_SECRET") or input("Client secret: ").strip()
    state = secrets.token_urlsafe(16)
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": cid, "response_type": "code", "redirect_uri": REDIRECT,
        "scope": SCOPES, "state": state,
    })
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if not self.path.startswith("/callback"):
                self.send_response(404); self.end_headers(); return
            if q.get("state", [""])[0] != state:
                result["error"] = "state mismatch"
            elif "code" in q:
                result["code"] = q["code"][0]
            else:
                result["error"] = q.get("error", ["no code"])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done - you can close this tab and go back to the terminal.")

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
    print("Opening the Spotify sign-in page. If it doesn't open, visit:\n" + url + "\n")
    webbrowser.open(url)
    while not result:
        server.handle_request()
    server.server_close()
    if "error" in result:
        sys.exit("Spotify sign-in failed: " + result["error"])

    basic = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    body = urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": result["code"], "redirect_uri": REDIRECT,
    }).encode()
    req = urllib.request.Request("https://accounts.spotify.com/api/token", data=body, headers={
        "Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        tokens = json.load(r)
    print("SPOTIFY_REFRESH_TOKEN =", tokens["refresh_token"])


if __name__ == "__main__":
    main()
