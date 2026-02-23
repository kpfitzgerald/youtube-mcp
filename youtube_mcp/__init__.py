"""FastMCP server for YouTube — videos, channels, playlists, comments, analytics."""

from fastmcp import FastMCP

from .auth import get_services

mcp = FastMCP("youtube")

# Lazy-init services
_yt = None
_analytics = None


def _get_services():
    """Lazy-initialize YouTube API service clients."""
    global _yt, _analytics
    if _yt is None or _analytics is None:
        _yt, _analytics = get_services()
    return _yt, _analytics


# ---------------------------------------------------------------------------
# Videos (6 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def search_videos(
    query: str,
    max_results: int = 10,
    order: str = "relevance",
    video_type: str = "any",
) -> list[dict]:
    """Search YouTube videos by query. Costs 100 quota units per call.

    Args:
        query: Search query string
        max_results: Number of results (1-50, default 10)
        order: Sort order — relevance, date, rating, viewCount, title
        video_type: Filter — any, episode, movie
    """
    yt, _ = _get_services()
    resp = yt.search().list(
        part="snippet",
        q=query,
        type="video",
        maxResults=min(max_results, 50),
        order=order,
        videoType=video_type,
    ).execute()
    return [
        {
            "video_id": item["id"]["videoId"],
            "title": item["snippet"]["title"],
            "channel": item["snippet"]["channelTitle"],
            "published": item["snippet"]["publishedAt"],
            "description": item["snippet"]["description"],
        }
        for item in resp.get("items", [])
    ]


@mcp.tool()
def get_video_details(video_ids: str) -> list[dict]:
    """Get detailed metadata for one or more videos. Costs 1 quota unit.

    Args:
        video_ids: Comma-separated video IDs (up to 50)
    """
    yt, _ = _get_services()
    resp = yt.videos().list(
        part="snippet,contentDetails,statistics",
        id=video_ids,
    ).execute()
    return [
        {
            "video_id": item["id"],
            "title": item["snippet"]["title"],
            "channel": item["snippet"]["channelTitle"],
            "published": item["snippet"]["publishedAt"],
            "description": item["snippet"]["description"],
            "tags": item["snippet"].get("tags", []),
            "category_id": item["snippet"].get("categoryId"),
            "duration": item["contentDetails"]["duration"],
            "view_count": item["statistics"].get("viewCount"),
            "like_count": item["statistics"].get("likeCount"),
            "comment_count": item["statistics"].get("commentCount"),
        }
        for item in resp.get("items", [])
    ]


@mcp.tool()
def upload_video(
    file_path: str,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    category_id: str = "22",
    privacy_status: str = "private",
) -> dict:
    """Upload a video file to YouTube. Costs 1600 quota units. Resumable upload.

    Args:
        file_path: Absolute path to the video file on disk
        title: Video title
        description: Video description
        tags: List of tags
        category_id: YouTube category ID (default "22" = People & Blogs)
        privacy_status: private, unlisted, or public (default private)
    """
    from googleapiclient.http import MediaFileUpload

    yt, _ = _get_services()
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags or [],
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": privacy_status,
        },
    }
    media = MediaFileUpload(file_path, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    return {
        "video_id": response["id"],
        "title": response["snippet"]["title"],
        "url": f"https://youtu.be/{response['id']}",
        "privacy": response["status"]["privacyStatus"],
    }


@mcp.tool()
def update_video(
    video_id: str,
    title: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
    category_id: str | None = None,
    privacy_status: str | None = None,
) -> dict:
    """Update video metadata. Costs 50 quota units. Only provided fields are changed.

    Args:
        video_id: The video ID to update
        title: New title (or None to keep current)
        description: New description (or None to keep current)
        tags: New tags list (or None to keep current)
        category_id: New category ID (or None to keep current)
        privacy_status: New privacy — private, unlisted, public (or None to keep current)
    """
    yt, _ = _get_services()
    # Fetch current metadata
    current = yt.videos().list(part="snippet,status", id=video_id).execute()
    items = current.get("items", [])
    if not items:
        return {"error": f"Video {video_id} not found"}

    snippet = items[0]["snippet"]
    status = items[0]["status"]

    body = {
        "id": video_id,
        "snippet": {
            "title": title if title is not None else snippet["title"],
            "description": description if description is not None else snippet.get("description", ""),
            "tags": tags if tags is not None else snippet.get("tags", []),
            "categoryId": category_id if category_id is not None else snippet.get("categoryId", "22"),
        },
        "status": {
            "privacyStatus": privacy_status if privacy_status is not None else status.get("privacyStatus"),
        },
    }

    resp = yt.videos().update(part="snippet,status", body=body).execute()
    return {
        "video_id": resp["id"],
        "title": resp["snippet"]["title"],
        "privacy": resp["status"]["privacyStatus"],
        "status": "updated",
    }


@mcp.tool()
def delete_video(video_id: str) -> dict:
    """Delete a video. Costs 50 quota units. This is irreversible.

    Args:
        video_id: The video ID to delete
    """
    yt, _ = _get_services()
    yt.videos().delete(id=video_id).execute()
    return {"video_id": video_id, "status": "deleted"}


@mcp.tool()
def get_captions(video_id: str) -> list[dict]:
    """List available caption tracks for a video. Costs 200 quota units to download.

    Args:
        video_id: The video ID
    """
    yt, _ = _get_services()
    resp = yt.captions().list(part="snippet", videoId=video_id).execute()
    results = []
    for item in resp.get("items", []):
        snippet = item["snippet"]
        results.append({
            "caption_id": item["id"],
            "language": snippet.get("language"),
            "name": snippet.get("name"),
            "track_kind": snippet.get("trackKind"),
            "is_auto": snippet.get("trackKind") == "ASR",
        })
    return results


# ---------------------------------------------------------------------------
# Channels (2 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def get_my_channel() -> dict:
    """Get info about the authenticated user's YouTube channel. Costs 1 quota unit."""
    yt, _ = _get_services()
    resp = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
    items = resp.get("items", [])
    if not items:
        return {"error": "No channel found for authenticated user"}
    ch = items[0]
    return {
        "channel_id": ch["id"],
        "title": ch["snippet"]["title"],
        "description": ch["snippet"].get("description", ""),
        "custom_url": ch["snippet"].get("customUrl"),
        "subscriber_count": ch["statistics"].get("subscriberCount"),
        "video_count": ch["statistics"].get("videoCount"),
        "view_count": ch["statistics"].get("viewCount"),
        "uploads_playlist": ch["contentDetails"]["relatedPlaylists"]["uploads"],
    }


@mcp.tool()
def list_channel_videos(
    channel_id: str,
    max_results: int = 25,
    order: str = "date",
) -> list[dict]:
    """List videos on a channel. Costs 100 quota units (uses search.list).

    Args:
        channel_id: The channel ID
        max_results: Number of results (1-50, default 25)
        order: Sort order — date, rating, viewCount, relevance, title
    """
    yt, _ = _get_services()
    resp = yt.search().list(
        part="snippet",
        channelId=channel_id,
        type="video",
        maxResults=min(max_results, 50),
        order=order,
    ).execute()
    return [
        {
            "video_id": item["id"]["videoId"],
            "title": item["snippet"]["title"],
            "published": item["snippet"]["publishedAt"],
            "description": item["snippet"]["description"],
        }
        for item in resp.get("items", [])
    ]


# ---------------------------------------------------------------------------
# Playlists (6 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def list_playlists(
    channel_id: str | None = None,
    max_results: int = 25,
) -> list[dict]:
    """List playlists. If channel_id is omitted, lists the authenticated user's playlists. Costs 1 quota unit.

    Args:
        channel_id: Channel ID to list playlists for (omit for your own)
        max_results: Number of results (1-50, default 25)
    """
    yt, _ = _get_services()
    params = {"part": "snippet,contentDetails", "maxResults": min(max_results, 50)}
    if channel_id:
        params["channelId"] = channel_id
    else:
        params["mine"] = True
    resp = yt.playlists().list(**params).execute()
    return [
        {
            "playlist_id": item["id"],
            "title": item["snippet"]["title"],
            "description": item["snippet"].get("description", ""),
            "item_count": item["contentDetails"]["itemCount"],
            "published": item["snippet"]["publishedAt"],
        }
        for item in resp.get("items", [])
    ]


@mcp.tool()
def create_playlist(
    title: str,
    description: str = "",
    privacy_status: str = "private",
) -> dict:
    """Create a new playlist. Costs 50 quota units.

    Args:
        title: Playlist title
        description: Playlist description
        privacy_status: private, unlisted, or public (default private)
    """
    yt, _ = _get_services()
    body = {
        "snippet": {"title": title, "description": description},
        "status": {"privacyStatus": privacy_status},
    }
    resp = yt.playlists().insert(part="snippet,status", body=body).execute()
    return {
        "playlist_id": resp["id"],
        "title": resp["snippet"]["title"],
        "privacy": resp["status"]["privacyStatus"],
        "url": f"https://www.youtube.com/playlist?list={resp['id']}",
    }


@mcp.tool()
def update_playlist(
    playlist_id: str,
    title: str | None = None,
    description: str | None = None,
    privacy_status: str | None = None,
) -> dict:
    """Update playlist metadata. Costs 50 quota units.

    Args:
        playlist_id: The playlist ID
        title: New title (or None to keep current)
        description: New description (or None to keep current)
        privacy_status: New privacy — private, unlisted, public (or None to keep current)
    """
    yt, _ = _get_services()
    current = yt.playlists().list(part="snippet,status", id=playlist_id).execute()
    items = current.get("items", [])
    if not items:
        return {"error": f"Playlist {playlist_id} not found"}

    snippet = items[0]["snippet"]
    status = items[0]["status"]

    body = {
        "id": playlist_id,
        "snippet": {
            "title": title if title is not None else snippet["title"],
            "description": description if description is not None else snippet.get("description", ""),
        },
        "status": {
            "privacyStatus": privacy_status if privacy_status is not None else status.get("privacyStatus"),
        },
    }
    resp = yt.playlists().update(part="snippet,status", body=body).execute()
    return {
        "playlist_id": resp["id"],
        "title": resp["snippet"]["title"],
        "privacy": resp["status"]["privacyStatus"],
        "status": "updated",
    }


@mcp.tool()
def delete_playlist(playlist_id: str) -> dict:
    """Delete a playlist. Costs 50 quota units. This is irreversible.

    Args:
        playlist_id: The playlist ID to delete
    """
    yt, _ = _get_services()
    yt.playlists().delete(id=playlist_id).execute()
    return {"playlist_id": playlist_id, "status": "deleted"}


@mcp.tool()
def list_playlist_items(
    playlist_id: str,
    max_results: int = 50,
) -> list[dict]:
    """List videos in a playlist. Costs 1 quota unit.

    Args:
        playlist_id: The playlist ID
        max_results: Number of results (1-50, default 50)
    """
    yt, _ = _get_services()
    resp = yt.playlistItems().list(
        part="snippet,contentDetails",
        playlistId=playlist_id,
        maxResults=min(max_results, 50),
    ).execute()
    return [
        {
            "item_id": item["id"],
            "video_id": item["contentDetails"]["videoId"],
            "title": item["snippet"]["title"],
            "position": item["snippet"]["position"],
            "added_at": item["snippet"]["publishedAt"],
        }
        for item in resp.get("items", [])
    ]


@mcp.tool()
def add_to_playlist(playlist_id: str, video_id: str) -> dict:
    """Add a video to a playlist. Costs 50 quota units.

    Args:
        playlist_id: The playlist ID
        video_id: The video ID to add
    """
    yt, _ = _get_services()
    body = {
        "snippet": {
            "playlistId": playlist_id,
            "resourceId": {"kind": "youtube#video", "videoId": video_id},
        }
    }
    resp = yt.playlistItems().insert(part="snippet", body=body).execute()
    return {
        "item_id": resp["id"],
        "playlist_id": playlist_id,
        "video_id": video_id,
        "position": resp["snippet"]["position"],
    }


# ---------------------------------------------------------------------------
# Comments (4 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def list_comments(
    video_id: str,
    max_results: int = 20,
    order: str = "relevance",
) -> list[dict]:
    """List top-level comments on a video. Costs 1 quota unit.

    Args:
        video_id: The video ID
        max_results: Number of comment threads (1-100, default 20)
        order: Sort — relevance or time
    """
    yt, _ = _get_services()
    resp = yt.commentThreads().list(
        part="snippet",
        videoId=video_id,
        maxResults=min(max_results, 100),
        order=order,
    ).execute()
    results = []
    for item in resp.get("items", []):
        top = item["snippet"]["topLevelComment"]["snippet"]
        results.append({
            "comment_id": item["id"],
            "author": top["authorDisplayName"],
            "text": top["textDisplay"],
            "like_count": top["likeCount"],
            "published": top["publishedAt"],
            "reply_count": item["snippet"]["totalReplyCount"],
        })
    return results


@mcp.tool()
def add_comment(video_id: str, text: str) -> dict:
    """Post a top-level comment on a video. Costs 50 quota units.

    Args:
        video_id: The video ID to comment on
        text: Comment text
    """
    yt, _ = _get_services()
    body = {
        "snippet": {
            "videoId": video_id,
            "topLevelComment": {
                "snippet": {"textOriginal": text}
            },
        }
    }
    resp = yt.commentThreads().insert(part="snippet", body=body).execute()
    top = resp["snippet"]["topLevelComment"]
    return {
        "comment_id": resp["id"],
        "text": top["snippet"]["textDisplay"],
        "published": top["snippet"]["publishedAt"],
    }


@mcp.tool()
def reply_to_comment(parent_comment_id: str, text: str) -> dict:
    """Reply to a comment. Costs 50 quota units.

    Args:
        parent_comment_id: The comment ID to reply to
        text: Reply text
    """
    yt, _ = _get_services()
    body = {
        "snippet": {
            "parentId": parent_comment_id,
            "textOriginal": text,
        }
    }
    resp = yt.comments().insert(part="snippet", body=body).execute()
    return {
        "comment_id": resp["id"],
        "parent_id": parent_comment_id,
        "text": resp["snippet"]["textDisplay"],
        "published": resp["snippet"]["publishedAt"],
    }


@mcp.tool()
def delete_comment(comment_id: str) -> dict:
    """Delete a comment. Costs 50 quota units.

    Args:
        comment_id: The comment ID to delete
    """
    yt, _ = _get_services()
    yt.comments().delete(id=comment_id).execute()
    return {"comment_id": comment_id, "status": "deleted"}


# ---------------------------------------------------------------------------
# Subscriptions (3 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def list_subscriptions(max_results: int = 25) -> list[dict]:
    """List the authenticated user's subscriptions. Costs 1 quota unit.

    Args:
        max_results: Number of results (1-50, default 25)
    """
    yt, _ = _get_services()
    resp = yt.subscriptions().list(
        part="snippet",
        mine=True,
        maxResults=min(max_results, 50),
    ).execute()
    return [
        {
            "subscription_id": item["id"],
            "channel_id": item["snippet"]["resourceId"]["channelId"],
            "title": item["snippet"]["title"],
            "description": item["snippet"].get("description", ""),
        }
        for item in resp.get("items", [])
    ]


@mcp.tool()
def subscribe(channel_id: str) -> dict:
    """Subscribe to a YouTube channel. Costs 50 quota units.

    Args:
        channel_id: The channel ID to subscribe to
    """
    yt, _ = _get_services()
    body = {
        "snippet": {
            "resourceId": {"kind": "youtube#channel", "channelId": channel_id}
        }
    }
    resp = yt.subscriptions().insert(part="snippet", body=body).execute()
    return {
        "subscription_id": resp["id"],
        "channel_id": channel_id,
        "title": resp["snippet"]["title"],
    }


@mcp.tool()
def unsubscribe(subscription_id: str) -> dict:
    """Unsubscribe (delete a subscription). Costs 50 quota units.

    Args:
        subscription_id: The subscription ID (from list_subscriptions)
    """
    yt, _ = _get_services()
    yt.subscriptions().delete(id=subscription_id).execute()
    return {"subscription_id": subscription_id, "status": "unsubscribed"}


# ---------------------------------------------------------------------------
# Analytics (2 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def get_channel_analytics(
    start_date: str,
    end_date: str,
    metrics: str = "views,estimatedMinutesWatched,subscribersGained,subscribersLost,likes,dislikes",
    dimensions: str = "",
) -> dict:
    """Get channel-level analytics. Requires yt-analytics.readonly scope.

    Args:
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        metrics: Comma-separated metrics (default: views,estimatedMinutesWatched,subscribersGained,subscribersLost,likes,dislikes)
        dimensions: Optional comma-separated dimensions (e.g. day, country, video)
    """
    _, analytics = _get_services()
    params = {
        "ids": "channel==MINE",
        "startDate": start_date,
        "endDate": end_date,
        "metrics": metrics,
    }
    if dimensions:
        params["dimensions"] = dimensions
    resp = analytics.reports().query(**params).execute()
    return {
        "column_headers": [h["name"] for h in resp.get("columnHeaders", [])],
        "rows": resp.get("rows", []),
        "kind": resp.get("kind"),
    }


@mcp.tool()
def get_video_analytics(
    video_id: str,
    start_date: str,
    end_date: str,
    metrics: str = "views,estimatedMinutesWatched,averageViewDuration,likes,dislikes,shares",
) -> dict:
    """Get analytics for a specific video. Requires yt-analytics.readonly scope.

    Args:
        video_id: The video ID to get analytics for
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        metrics: Comma-separated metrics (default: views,estimatedMinutesWatched,averageViewDuration,likes,dislikes,shares)
    """
    _, analytics = _get_services()
    resp = analytics.reports().query(
        ids="channel==MINE",
        startDate=start_date,
        endDate=end_date,
        metrics=metrics,
        filters=f"video=={video_id}",
    ).execute()
    return {
        "video_id": video_id,
        "column_headers": [h["name"] for h in resp.get("columnHeaders", [])],
        "rows": resp.get("rows", []),
    }


# ---------------------------------------------------------------------------
# Misc (2 tools)
# ---------------------------------------------------------------------------


@mcp.tool()
def list_categories(region_code: str = "US") -> list[dict]:
    """List available YouTube video categories. Costs 1 quota unit.

    Args:
        region_code: ISO 3166-1 alpha-2 country code (default US)
    """
    yt, _ = _get_services()
    resp = yt.videoCategories().list(part="snippet", regionCode=region_code).execute()
    return [
        {
            "category_id": item["id"],
            "title": item["snippet"]["title"],
            "assignable": item["snippet"].get("assignable", False),
        }
        for item in resp.get("items", [])
    ]


@mcp.tool()
def set_thumbnail(video_id: str, file_path: str) -> dict:
    """Upload a custom thumbnail for a video. Costs 50 quota units.

    Args:
        video_id: The video ID
        file_path: Absolute path to the thumbnail image (JPEG, PNG, GIF, BMP; max 2MB)
    """
    from googleapiclient.http import MediaFileUpload

    yt, _ = _get_services()
    media = MediaFileUpload(file_path, mimetype="image/jpeg")
    resp = yt.thumbnails().set(videoId=video_id, media_body=media).execute()
    items = resp.get("items", [])
    if items:
        return {
            "video_id": video_id,
            "thumbnails": {k: v.get("url") for k, v in items[0].items() if isinstance(v, dict)},
            "status": "set",
        }
    return {"video_id": video_id, "status": "set"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    """Run the MCP server."""
    mcp.run()


if __name__ == "__main__":
    main()
