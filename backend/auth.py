"""
Google OAuth token verification — replaces the Firebase JWT verifier.

The frontend signs users in with @react-oauth/google (Google Identity Services)
which issues Google OAuth 2.0 access tokens. We verify them by calling
Google's tokeninfo endpoint, which returns the token's claims including
the user's Google ID (sub), email, and profile info.

No Firebase dependency here at all.
"""

import os
import hashlib
import httpx
import time
from fastapi import HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

GOOGLE_CLIENT_ID = os.getenv(
    "GOOGLE_CLIENT_ID",
    "101298044126-5r2gsa1ssfju9qab5jdk01tjs16qutdt.apps.googleusercontent.com",
)

GOOGLE_TOKENINFO_URL = "https://www.googleapis.com/oauth2/v3/tokeninfo"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"

security = HTTPBearer()

# Short-lived in-memory cache: sha256(token) -> (user_data, expires_at)
_TOKEN_CACHE: dict[str, tuple[dict, float]] = {}
_TOKEN_CACHE_TTL = 60.0
_TOKEN_CACHE_MAX = 500
_http_client: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=10)
    return _http_client


async def verify_google_token(
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    """
    FastAPI dependency that validates a Google OAuth 2.0 access token and
    returns a user dict with uid, email, name, and picture.
    Uses a short-TTL (60s) cache keyed by SHA-256 hash of the token.
    """
    token = credentials.credentials

    if not token or token == "test":
        raise HTTPException(status_code=401, detail="Invalid token")

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.time()
    cached = _TOKEN_CACHE.get(token_hash)
    if cached and now < cached[1]:
        return cached[0]

    try:
        client = _get_http_client()
        # Fetch user info directly from Google using the access token
        response = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {token}"},
        )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token rejected by Google",
                headers={"WWW-Authenticate": "Bearer"},
            )

        profile = response.json()

        # Google returns an error field in the JSON body for bad tokens
        if "error" in profile:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Google token error: {profile.get('error_description', profile['error'])}",
                headers={"WWW-Authenticate": "Bearer"},
            )

        uid = profile.get("sub")
        email = profile.get("email", "")

        if not uid:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token missing 'sub' claim",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user_data = {
            "uid": uid,
            "email": email,
            "name": profile.get("name", ""),
            "picture": profile.get("picture", ""),
            "email_verified": profile.get("email_verified", False),
        }

        # Cache user email for background jobs (email notifications, etc.)
        if uid and email:
            import json
            import pathlib

            cache_file = str(pathlib.Path(__file__).parent / "user_emails.json")
            try:
                if os.path.exists(cache_file):
                    with open(cache_file, "r") as f:
                        cache = json.load(f)
                else:
                    cache = {}

                if cache.get(uid, {}).get("email") != email:
                    cache[uid] = {"email": email, "name": user_data["name"]}
                    with open(cache_file, "w") as f:
                        json.dump(cache, f)
            except Exception:
                pass  # Non-critical — don't fail auth if caching breaks

        if len(_TOKEN_CACHE) >= _TOKEN_CACHE_MAX:
            expired = [k for k, (_, exp) in _TOKEN_CACHE.items() if now >= exp]
            for k in expired:
                _TOKEN_CACHE.pop(k, None)
            if len(_TOKEN_CACHE) >= _TOKEN_CACHE_MAX:
                _TOKEN_CACHE.clear()
        _TOKEN_CACHE[token_hash] = (user_data, now + _TOKEN_CACHE_TTL)

        return user_data

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )
