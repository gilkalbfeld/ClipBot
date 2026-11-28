"""TikTok: connect the ViceClips account (Login Kit) and post clips (Content Posting API).

Until TikTok approves the app, posts can only be private ("Only me") and the TikTok account itself
must be set to private. After approval, public posting works.
"""
import secrets
import time
import urllib.parse

import requests

AUTH = "https://www.tiktok.com/v2/auth/authorize/"
API = "https://open.tiktokapis.com/v2"
SCOPES = "user.info.basic,video.upload,video.publish"
STATE = "tiktok"


def auth_url(client_key, redirect_uri):
    q = {"client_key": client_key, "scope": SCOPES, "response_type": "code",
         "redirect_uri": redirect_uri, "state": f"{STATE}-{secrets.token_hex(4)}"}
    return AUTH + "?" + urllib.parse.urlencode(q)


def is_tiktok_state(state):
    return (state or "").startswith(STATE)


def _token(data):
    r = requests.post(f"{API}/oauth/token/", data=data, timeout=30,
                      headers={"Content-Type": "application/x-www-form-urlencoded"})
    j = r.json()
    if "access_token" not in j:
        raise RuntimeError(j.get("error_description") or j.get("error") or str(j)[:200])
    return j   # access_token (24h), refresh_token (1 year), open_id


def exchange_code(client_key, client_secret, redirect_uri, code):
    return _token({"client_key": client_key, "client_secret": client_secret, "code": code,
                   "grant_type": "authorization_code", "redirect_uri": redirect_uri})


def refresh(client_key, client_secret, refresh_token):
    return _token({"client_key": client_key, "client_secret": client_secret,
                   "grant_type": "refresh_token", "refresh_token": refresh_token})


class TikTok:
    def __init__(self, access_token):
        self.h = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json; charset=UTF-8"}

    def _post(self, path, body=None):
        r = requests.post(f"{API}{path}", headers=self.h, json=body or {}, timeout=60)
        j = r.json()
        err = (j.get("error") or {})
        if err.get("code") not in (None, "ok"):
            raise RuntimeError(f'{err.get("code")}: {err.get("message", "")}'[:300])
        return j.get("data") or {}

    def user(self):
        r = requests.get(f"{API}/user/info/", headers=self.h, timeout=30,
                         params={"fields": "open_id,display_name,avatar_url"})
        return (r.json().get("data") or {}).get("user") or {}

    def creator_info(self):
        """Nickname, allowed privacy options, max length, and whether comments/duet/stitch are allowed."""
        return self._post("/post/publish/creator_info/query/")

    def _upload(self, upload_url, video):
        size = len(video)
        r = requests.put(upload_url, data=video, timeout=300, headers={
            "Content-Type": "video/mp4", "Content-Length": str(size),
            "Content-Range": f"bytes 0-{size - 1}/{size}"})
        if r.status_code not in (200, 201):
            raise RuntimeError(f"upload failed ({r.status_code}): {r.text[:200]}")

    def post(self, video, caption, privacy, allow_comment, allow_duet, allow_stitch,
             your_brand=False, branded=False):
        """Direct post. Returns publish_id."""
        size = len(video)
        d = self._post("/post/publish/video/init/", {
            "post_info": {"title": caption[:2200], "privacy_level": privacy,
                          "disable_comment": not allow_comment, "disable_duet": not allow_duet,
                          "disable_stitch": not allow_stitch, "video_cover_timestamp_ms": 1000,
                          "brand_content_toggle": bool(branded), "brand_organic_toggle": bool(your_brand)},
            "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size,
                            "total_chunk_count": 1}})
        self._upload(d["upload_url"], video)
        return d["publish_id"]

    def draft(self, video):
        """Sends the clip to the TikTok app's inbox so you can finish posting it there."""
        size = len(video)
        d = self._post("/post/publish/inbox/video/init/", {
            "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size,
                            "total_chunk_count": 1}})
        self._upload(d["upload_url"], video)
        return d["publish_id"]

    def status(self, publish_id, wait=40):
        """Polls until TikTok finishes (or gives up after `wait` seconds)."""
        end, s = time.time() + wait, {}
        while time.time() < end:
            s = self._post("/post/publish/status/fetch/", {"publish_id": publish_id})
            if s.get("status") in ("PUBLISH_COMPLETE", "SEND_TO_USER_INBOX", "FAILED"):
                break
            time.sleep(4)
        return s
