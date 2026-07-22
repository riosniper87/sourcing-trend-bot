import os
from typing import List, Dict, Any

import requests

DATALAB_URL = "https://openapi.naver.com/v1/datalab/search"
DATALAB_SHOPPING_KEYWORDS_URL = "https://openapi.naver.com/v1/datalab/shopping/category/keywords"
SEARCH_URL = "https://openapi.naver.com/v1/search/{endpoint}.json"


class NaverClient:
    def __init__(self, client_id: str = None, client_secret: str = None):
        self.client_id = client_id or os.environ["NAVER_CLIENT_ID"]
        self.client_secret = client_secret or os.environ["NAVER_CLIENT_SECRET"]
        self._headers = {
            "X-Naver-Client-Id": self.client_id,
            "X-Naver-Client-Secret": self.client_secret,
        }

    def datalab_search_trend(
        self,
        keyword_groups: Dict[str, List[str]],
        start_date: str,
        end_date: str,
        time_unit: str = "date",
    ) -> Dict[str, Any]:
        """상대 검색량 비교. keyword_groups: {그룹명(=세부품목): [키워드,...]}, 최대 5그룹."""
        if len(keyword_groups) > 5:
            raise ValueError("데이터랩 API는 한 번에 최대 5개 그룹까지만 비교 가능합니다.")

        body = {
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": time_unit,
            "keywordGroups": [
                {"groupName": name, "keywords": keywords}
                for name, keywords in keyword_groups.items()
            ],
        }
        resp = requests.post(
            DATALAB_URL,
            json=body,
            headers={**self._headers, "Content-Type": "application/json"},
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json()

    def datalab_shopping_category_keywords(
        self,
        category: str,
        keyword_groups: Dict[str, List[str]],
        start_date: str,
        end_date: str,
        time_unit: str = "date",
    ) -> Dict[str, Any]:
        """지정한 쇼핑 카테고리 안에서 키워드들의 상대 검색 트렌드 비교. 최대 5그룹.

        일반 검색어트렌드(datalab_search_trend)와 달리 무관한 일반 웹검색이 섞이지
        않고, 실제 그 쇼핑 카테고리 내 검색만 반영되어 더 정확하다. category는
        네이버쇼핑 카테고리 코드(cid) — category_mapper.py가 자동 탐지해서 넘겨준다.
        """
        if len(keyword_groups) > 5:
            raise ValueError("쇼핑인사이트 키워드 비교는 한 번에 최대 5개 그룹까지만 가능합니다.")

        body = {
            "startDate": start_date,
            "endDate": end_date,
            "timeUnit": time_unit,
            "category": category,
            "keyword": [
                {"name": name, "param": keywords} for name, keywords in keyword_groups.items()
            ],
            "device": "",
            "gender": "",
            "ages": [],
        }
        resp = requests.post(
            DATALAB_SHOPPING_KEYWORDS_URL,
            json=body,
            headers={**self._headers, "Content-Type": "application/json"},
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json()

    def search_news(self, query: str, display: int = 10, sort: str = "sim") -> List[Dict[str, Any]]:
        return self._search("news", query, display, sort)

    def search_blog(self, query: str, display: int = 10, sort: str = "sim") -> List[Dict[str, Any]]:
        return self._search("blog", query, display, sort)

    def search_shop(self, query: str, display: int = 20, sort: str = "sim") -> List[Dict[str, Any]]:
        """실제 판매 중인 상품 목록. 네이버 오픈API 앱에 '검색(쇼핑)' 권한이 활성화돼 있어야 함."""
        return self._search("shop", query, display, sort)

    def _search(self, endpoint: str, query: str, display: int, sort: str) -> List[Dict[str, Any]]:
        resp = requests.get(
            SEARCH_URL.format(endpoint=endpoint),
            params={"query": query, "display": display, "sort": sort},
            headers=self._headers,
            timeout=10,
        )
        resp.raise_for_status()
        return resp.json().get("items", [])
