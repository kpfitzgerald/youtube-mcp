"""OAuth credential loading and YouTube API service construction."""

import json
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

CONFIG_DIR = Path.home() / ".config" / "youtube-mcp"
CREDENTIALS_FILE = CONFIG_DIR / "credentials.json"
TOKEN_FILE = CONFIG_DIR / "token.json"

SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


def _load_credentials() -> Credentials:
    """Load OAuth credentials from token.json, refreshing if expired."""
    if not TOKEN_FILE.exists():
        raise FileNotFoundError(
            f"Token file not found at {TOKEN_FILE}. "
            "Run: cd ~/youtube-mcp && uv run python -m youtube_mcp.auth"
        )

    token_data = json.loads(TOKEN_FILE.read_text())

    # Read client_id/client_secret from credentials.json for refresh
    client_id = None
    client_secret = None
    if CREDENTIALS_FILE.exists():
        cred_data = json.loads(CREDENTIALS_FILE.read_text())
        installed = cred_data.get("installed", {})
        client_id = installed.get("client_id")
        client_secret = installed.get("client_secret")

    creds = Credentials(
        token=token_data.get("access_token"),
        refresh_token=token_data.get("refresh_token"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=SCOPES,
    )

    if creds.expired and creds.refresh_token:
        print("[youtube-mcp] Refreshing expired access token...", file=sys.stderr)
        creds.refresh(Request())
        _save_token(creds)
        print("[youtube-mcp] Token refreshed successfully.", file=sys.stderr)

    return creds


def _save_token(creds: Credentials) -> None:
    """Persist refreshed token data back to token.json."""
    token_data = {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "scope": " ".join(creds.scopes or SCOPES),
        "token_type": "Bearer",
    }
    TOKEN_FILE.write_text(json.dumps(token_data, indent=2))


def get_services():
    """Build and return (youtube_service, youtube_analytics_service) using OAuth credentials."""
    creds = _load_credentials()
    youtube = build("youtube", "v3", credentials=creds)
    analytics = build("youtubeAnalytics", "v2", credentials=creds)
    return youtube, analytics


if __name__ == "__main__":
    from google_auth_oauthlib.flow import InstalledAppFlow

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    if not CREDENTIALS_FILE.exists():
        print(
            f"ERROR: Place your OAuth client credentials at {CREDENTIALS_FILE}\n"
            "Copy from: ~/.config/google-docs-mcp/credentials.json",
            file=sys.stderr,
        )
        sys.exit(1)

    print(f"Starting OAuth flow for scopes: {SCOPES}", file=sys.stderr)
    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
    creds = flow.run_local_server(port=0)

    token_data = {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
        "scope": " ".join(SCOPES),
        "token_type": "Bearer",
    }
    TOKEN_FILE.write_text(json.dumps(token_data, indent=2))
    print(f"Token saved to {TOKEN_FILE}", file=sys.stderr)

    # Verify
    youtube, analytics = get_services()
    resp = youtube.channels().list(part="snippet", mine=True).execute()
    items = resp.get("items", [])
    if items:
        print(f"Authenticated as: {items[0]['snippet']['title']}", file=sys.stderr)
    else:
        print("Authenticated but no channel found for this account.", file=sys.stderr)
