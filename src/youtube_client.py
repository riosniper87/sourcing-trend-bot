import os
from datetime import datetime, timedelta, timezone
from typing import List, Dict, Any

import requests

BASE_URL = "https://www.googleapis.com/youtube/v3"


class YoutubeClient:
    def __init__(self, api_key: str = None):
        self.api_key = api_key or os.environ["YOUTUBE_API_KEY"]

    def search_videos(
        self,
        query: str,
        max_results: int = 15,
        months_back: int = 3,
        order: str = "viewCount",
    ) -> List[Dict[str, Any]]:
        """search.list = 100유닛/호출. 세부품목당 호출 횟수를 늘리지 않도록 주의."""
        published_after = (
            datetime.now(timezone.utc) - timedelta(days=30 * months_back)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

        resp = requests.get(
            f"{BASE_URL}/search",
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "order": order,
                "publishedAfter": published_after,
                "maxResults": max_results,
                "regionCode": "KR",
                "relevanceLanguage": "ko",
                "key": self.api_key,
            },
            timeout=10,
        )
        resp.raise_for_status()
        items = resp.json().get("items", [])
        return [
            {
                "video_id": item["id"]["videoId"],
                "title": item["snippet"]["title"],
                "description": item["snippet"]["description"],
                "channel_title": item["snippet"]["channelTitle"],
                "published_at": item["snippet"]["publishedAt"],
            }
            for item in items
        ]

    def count_videos(self, query: str, months_back: int = 6) -> int:
        """검색 결과 총 개수(추정치)만 필요할 때. search.list의 pageInfo.totalResults 재사용,
        maxResults=1이어도 quota 비용은 동일(100유닛)하니 호출 횟수 자체를 아끼는 게 중요."""
        published_after = (
            datetime.now(timezone.utc) - timedelta(days=30 * months_back)
        ).strftime("%Y-%m-%dT%H:%M:%SZ")

        resp = requests.get(
            f"{BASE_URL}/search",
            params={
                "part": "snippet",
                "q": query,
                "type": "video",
                "publishedAfter": published_after,
                "maxResults": 1,
                "regionCode": "KR",
                "relevanceLanguage": "ko",
                "key": self.api_key,
            },
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json().get("pageInfo", {}).get("totalResults", 0)

    def get_comments(self, video_id: str, max_results: int = 30) -> List[str]:
        """commentThreads.list = 1유닛/호출. 댓글이 막혀있는 영상은 빈 리스트 반환."""
        try:
            resp = requests.get(
                f"{BASE_URL}/commentThreads",
                params={
                    "part": "snippet",
                    "videoId": video_id,
                    "maxResults": max_results,
                    "order": "relevance",
                    "textFormat": "plainText",
                    "key": self.api_key,
                },
                timeout=10,
            )
            resp.raise_for_status()
        except requests.HTTPError:
            return []

        items = resp.json().get("items", [])
        return [
            item["snippet"]["topLevelComment"]["snippet"]["textDisplay"]
            for item in items
        ]
