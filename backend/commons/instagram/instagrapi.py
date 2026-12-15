from __future__ import annotations

import asyncio
from datetime import timezone
from pathlib import Path
from typing import Any, Optional

from instagrapi import Client
from instagrapi.exceptions import ClientLoginRequired, LoginRequired

from commons import settings
from commons.logger import logger
from .models import InstagramMedia, InstagramUser
from .client import InstagramClient

_SESSION_EXPIRED = (LoginRequired, ClientLoginRequired)


class InstagrapiClient(InstagramClient):
    def __init__(self) -> None:
        self._client = Client()
        self._logged_in = False
        self._lock = asyncio.Lock()
        # Anchor the session file next to the backend package instead of the
        # process CWD so it is reused no matter where the app is launched from.
        default_path = Path(__file__).resolve().parents[2] / "data" / "instagram_session.json"
        self._session_file = (
            Path(settings.instagram_session_file)
            if settings.instagram_session_file
            else default_path
        )

    @staticmethod
    def _normalize_sessionid(sessionid: str) -> str:
        """Accept a bare sessionid or the full ``sessionid=...; ...`` cookie string."""
        value = sessionid.strip().strip('"').strip("'")
        if value.startswith("sessionid="):
            value = value.split("=", 1)[1]
        return value.split(";", 1)[0].strip()

    def _persist_session(self) -> None:
        try:
            self._session_file.parent.mkdir(parents=True, exist_ok=True)
            self._client.dump_settings(self._session_file)
        except Exception as e:
            logger.warning(
                "Failed to persist Instagram session to {}: {}", self._session_file, e
            )

    def _login(self, force: bool = False) -> None:
        # Prefers credentials when available, unless INSTAGRAM_FORCE_SESSION_COOKIE is true.
        # Cookie-only deployments can seed/override via INSTAGRAM_SESSION_COOKIE.
        username = settings.instagram_username
        password = settings.instagram_password
        session_cookie = settings.instagram_session_cookie
        sessionid = self._normalize_sessionid(session_cookie) if session_cookie else ""

        has_credentials = bool(username and password)
        has_session_cookie = bool(sessionid)
        force_session_cookie = bool(settings.instagram_force_session_cookie and has_session_cookie)
        self._session_file.parent.mkdir(parents=True, exist_ok=True)

        # A forced refresh means the previous session was rejected, so start
        # from a clean client before restoring the device profile below.
        # An explicit cookie-force also discards stale persisted session state.
        if force or force_session_cookie:
            self._client = Client()

        # Restore the device fingerprint and last known cookies. Keeping a
        # stable device profile is what keeps Instagram from invalidating the
        # session in the first place.
        loaded = False
        if self._session_file.exists() and not force_session_cookie:
            try:
                self._client.load_settings(self._session_file, override_app_version=True)
                loaded = True
            except Exception as e:
                logger.warning(
                    "Failed to load Instagram session file {}: {}", self._session_file, e
                )

        if not (has_credentials or has_session_cookie or loaded):
            raise RuntimeError(
                "Instagram credentials not configured. Set (INSTAGRAM_USERNAME and INSTAGRAM_PASSWORD) or INSTAGRAM_SESSION_COOKIE in environment."
            )

        try:
            if has_session_cookie and (force_session_cookie or not (loaded or has_credentials)):
                if force_session_cookie:
                    logger.info("Forcing Instagram login using INSTAGRAM_SESSION_COOKIE")
                self._client.login_by_sessionid(sessionid)
            elif has_session_cookie and loaded and not has_credentials:
                try:
                    self._client.account_info()
                except _SESSION_EXPIRED:
                    logger.warning("Saved Instagram session expired, using configured cookie")
                    self._client = Client()
                    self._client.login_by_sessionid(sessionid)
            elif has_credentials:
                # login() validates a loaded session and transparently
                # re-authenticates with the credentials once it expires.
                # relogin=True forces a fresh session after a rejection.
                self._client.login(username, password, relogin=force)
            elif has_session_cookie:
                self._client.login_by_sessionid(sessionid)
            else:
                # Only a persisted session is available; make sure it still works.
                self._client.account_info()
        except _SESSION_EXPIRED:
            logger.warning("Instagram session expired, re-authenticating")
            if has_session_cookie and (force_session_cookie or not has_credentials):
                self._client = Client()
                self._client.login_by_sessionid(sessionid)
            elif has_credentials:
                self._client.login(username, password, relogin=True)
            elif has_session_cookie:
                self._client = Client()
                self._client.login_by_sessionid(sessionid)
            else:
                raise RuntimeError(
                    "Instagram session expired and no credentials are configured to renew it."
                ) from None

        self._logged_in = True
        self._persist_session()
        logger.info(
            "Instagram login successful as @{}",
            getattr(self._client, "username", None) or username or "session",
        )

    async def _ensure_session(self, force: bool = False) -> None:
        if self._logged_in and not force:
            return

        async with self._lock:
            if self._logged_in and not force:
                return
            self._logged_in = False
            try:
                await asyncio.to_thread(self._login, force)
            except Exception as e:
                logger.error("Instagram login failed: {}", e)
                raise

    async def _call(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        """Run a synchronous instagrapi call, re-authenticating if the session expired."""
        await self._ensure_session()
        try:
            return await asyncio.to_thread(
                lambda: getattr(self._client, method_name)(*args, **kwargs)
            )
        except _SESSION_EXPIRED:
            logger.warning(
                "Instagram session expired during {}; re-authenticating", method_name
            )
            await self._ensure_session(force=True)
            return await asyncio.to_thread(
                lambda: getattr(self._client, method_name)(*args, **kwargs)
            )

    async def lookup_user(self, username: str) -> InstagramUser:
        try:
            user = await self._call("user_info_by_username", username)
            return InstagramUser(
                pk=str(user.pk),
                username=user.username,
                full_name=user.full_name,
                profile_pic_url=getattr(user, "profile_pic_url_hd", None)
                or getattr(user, "profile_pic_url", None),
                is_private=getattr(user, "is_private", False),
            )
        except Exception as e:
            logger.error("Failed to lookup user {}: {}", username, e)
            raise

    async def fetch_user_media(
        self,
        username_or_id: str,
        count: int = 12,
        max_id: Optional[str] = None,
    ) -> tuple[list[InstagramMedia], Optional[str]]:
        user_id = username_or_id
        if not username_or_id.isdigit():
            user = await self.lookup_user(username_or_id)
            user_id = user.pk

        try:
            medias, next_cursor = await self._call(
                "user_medias_paginated", user_id, amount=count, end_cursor=max_id or ""
            )
            media_list = []
            for media in medias:
                parsed = self._parse_media_item(media)
                if parsed:
                    media_list.append(parsed)
            return media_list, next_cursor or None
        except Exception as e:
            logger.error("Failed to fetch user media for {}: {}", username_or_id, e)
            raise

    async def fetch_user_posts(self, username: str, posts_limit: int = 10) -> list[dict]:
        all_media = []
        max_id = None
        while len(all_media) < posts_limit:
            batch, max_id = await self.fetch_user_media(
                username, count=min(12, posts_limit - len(all_media)), max_id=max_id
            )
            all_media.extend(batch)
            if not max_id:
                break
        return [
            {
                "shortcode": m.shortcode,
                "caption": m.caption,
                "image_url": m.image_url,
                "post_url": m.post_url,
                "taken_at": m.taken_at,
                "media_type": m.media_type,
                "raw_json": m.raw_json,
                "location_name": m.location_name,
                "lat": m.lat,
                "lng": m.lng,
                "location_external_id": m.location_external_id,
            }
            for m in all_media[:posts_limit]
        ]

    async def fetch_post(self, shortcode: str) -> dict:
        await self._ensure_session()

        async def _fetch():
            media_pk = await self._call("media_pk_from_code", shortcode)
            media = await self._call("media_info", media_pk)
            return self._parse_media_item(media)

        try:
            parsed = await _fetch()
        except _SESSION_EXPIRED:
            logger.warning("Instagram session expired during fetch_post, re-authenticating")
            async with self._lock:
                await asyncio.to_thread(self._login, True)
            parsed = await _fetch()

        if not parsed:
            raise ValueError(f"Could not fetch Instagram post {shortcode}")
        return {
            "shortcode": parsed.shortcode,
            "caption": parsed.caption,
            "image_url": parsed.image_url,
            "post_url": parsed.post_url,
            "taken_at": parsed.taken_at,
            "media_type": parsed.media_type,
            "raw_json": parsed.raw_json,
            "location_name": parsed.location_name,
            "lat": parsed.lat,
            "lng": parsed.lng,
            "location_external_id": parsed.location_external_id,
        }

    def _parse_media_item(self, media) -> Optional[InstagramMedia]:
        try:
            shortcode = getattr(media, "code", None) or getattr(media, "shortcode", None)
            if not shortcode:
                return None

            taken_at = getattr(media, "taken_at", None)
            if taken_at and taken_at.tzinfo is None:
                taken_at = taken_at.replace(tzinfo=timezone.utc)

            media_type = getattr(media, "media_type", 1)
            media_type_map = {1: "image", 2: "video", 8: "carousel"}
            media_type_str = media_type_map.get(media_type, "image") if isinstance(media_type, int) else str(media_type)

            image_url = None
            image_versions2 = getattr(media, "image_versions2", None)
            if image_versions2:
                candidates = getattr(image_versions2, "candidates", [])
                if candidates:
                    sorted_candidates = sorted(candidates, key=lambda c: getattr(c, "width", 0), reverse=True)
                    if sorted_candidates:
                        image_url = getattr(sorted_candidates[0], "url", None)
            if not image_url:
                image_url = getattr(media, "thumbnail_url", None) or getattr(media, "display_url", None)

            caption = getattr(media, "caption_text", None) or getattr(media, "caption", None)
            if hasattr(caption, "text"):
                caption = caption.text

            pk = getattr(media, "pk", None) or getattr(media, "id", None)

            location = getattr(media, "location", None)
            location_dict = None
            if location is not None:
                for attr in ("model_dump", "dict", "to_dict"):
                    method = getattr(location, attr, None)
                    if callable(method):
                        try:
                            location_dict = method()
                        except Exception:
                            location_dict = None
                        break
                if location_dict is None:
                    location_dict = {
                        "pk": getattr(location, "pk", None),
                        "name": getattr(location, "name", None),
                        "lat": getattr(location, "lat", None),
                        "lng": getattr(location, "lng", None),
                    }

            location_lat = (location_dict or {}).get("lat")
            location_lng = (location_dict or {}).get("lng")
            if location_lat is None:
                location_lat = getattr(media, "lat", None)
            if location_lng is None:
                location_lng = getattr(media, "lng", None)

            raw = {
                "pk": str(pk) if pk is not None else None,
                "media_type": media_type,
                "code": shortcode,
                "has_location": location is not None,
                "location": location_dict,
                "lat": location_lat,
                "lng": location_lng,
            }

            return InstagramMedia(
                shortcode=shortcode,
                caption=caption,
                image_url=image_url,
                post_url=f"https://www.instagram.com/p/{shortcode}/",
                taken_at=taken_at,
                media_type=media_type_str,
                raw_json=raw,
                location_name=(location_dict or {}).get("name") or None,
                lat=float(location_lat) if location_lat is not None else None,
                lng=float(location_lng) if location_lng is not None else None,
                location_external_id=(
                    str(location_dict["pk"])
                    if location_dict and location_dict.get("pk") is not None
                    else None
                ),
            )
        except Exception as e:
            logger.warning("Failed to parse media item: {}", e)
            return None

    async def close(self) -> None:
        # Never call logout() here: instagrapi's logout revokes the sessionid
        # server-side, which is exactly what makes the saved session expire.
        if self._logged_in:
            await asyncio.to_thread(self._persist_session)
        self._logged_in = False


_instance: Optional[InstagramClient] = None


async def get_client() -> InstagramClient:
    global _instance
    if _instance is None:
        _instance = InstagrapiClient()
    await _instance._ensure_session()
    return _instance


async def close_client() -> None:
    global _instance
    if _instance:
        await _instance.close()
        _instance = None


# Alias for compatibility
get_instagram_client = get_client
close_instagram_client = close_client
