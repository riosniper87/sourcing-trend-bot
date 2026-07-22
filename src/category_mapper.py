"""키워드가 속한 네이버쇼핑 최상위 카테고리를 자동으로 탐지하고 캐싱한다.

방식: 데이터랩 쇼핑인사이트 '카테고리 내 키워드 트렌드' API를 최상위 카테고리
후보 11개에 순서대로 질의해서, 응답 데이터가 가장 풍부한(빈 구간이 적고 검색비율
평균이 높은) 카테고리를 그 키워드가 속한 카테고리로 추정한다. 틀린 카테고리로
질의하면 데이터가 비거나(data: []) 값이 0에 가깝고, 맞는 카테고리면 촘촘한
시계열이 나온다는 걸 실제 API 응답으로 확인했다.

주의: 최상위 카테고리 코드 목록은 공식 문서를 직접 확인하지 못한 채(네트워크
정책상 developers.naver.com 접근 불가) 기존 지식으로 채운 것이다. 50000003
(디지털/가전), 50000008(생활/건강) 두 개는 실제 API 응답으로 검증됐고, 나머지는
추정치다. 탐지가 계속 실패하면 이 목록이 틀렸을 가능성을 의심할 것.

한 번 탐지된 결과는 storage/category_code_cache.json에 저장해 재사용한다 —
그래서 "분석 시작할 때 한 번만" 탐지 비용이 든다.
"""
import json
import os
from datetime import date, timedelta
from typing import Dict, Optional

from naver_client import NaverClient

TOP_LEVEL_CATEGORIES = {
    "패션의류": "50000000",
    "패션잡화": "50000001",
    "화장품/미용": "50000002",
    "디지털/가전": "50000003",
    "가구/인테리어": "50000004",
    "출산/육아": "50000005",
    "식품": "50000006",
    "스포츠/레저": "50000007",
    "생활/건강": "50000008",
    "여가/생활편의": "50000009",
    "면세점": "50000010",
}

_CACHE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "storage", "category_code_cache.json"
)


def _load_cache() -> Dict[str, str]:
    if not os.path.exists(_CACHE_PATH):
        return {}
    with open(_CACHE_PATH, encoding="utf-8") as f:
        return json.load(f)


def _save_cache(cache: Dict[str, str]) -> None:
    os.makedirs(os.path.dirname(_CACHE_PATH), exist_ok=True)
    with open(_CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)


def _richness(data_points) -> float:
    """'풍부함' 점수 = 구간 수를 압도적으로 우선시하고, 평균 검색비율은 동점 보조지표로만 씀.

    실제로 잘못된 카테고리에서 '비데'를 조회했더니 검색이 워낙 드물어서 데이터가
    4개 포인트만 왔는데, 그 4개가 전부 그 카테고리 내 최댓값(100)으로 정규화되면서
    평균 100이 나와 "구간수+평균" 방식으로는 오히려 이걸 진짜 카테고리(27개 포인트,
    평균 60대)보다 더 풍부하다고 오판했다. 데이터가 연속적으로 촘촘히 존재하는지
    (=구간 수)가 실제 카테고리 일치 여부를 훨씬 더 신뢰성 있게 나타낸다.
    """
    if not data_points:
        return 0.0
    avg_ratio = sum(p["ratio"] for p in data_points) / len(data_points)
    return len(data_points) * 100 + avg_ratio


def detect_category_code(
    keyword: str, naver_client: NaverClient, lookback_days: int = 90
) -> Optional[str]:
    """최상위 카테고리 11개에 keyword를 질의해 데이터가 가장 풍부한 카테고리를 고른다."""
    end_date = date.today()
    start_date = end_date - timedelta(days=lookback_days)

    best_code = None
    best_score = 0.0
    for code in TOP_LEVEL_CATEGORIES.values():
        try:
            result = naver_client.datalab_shopping_category_keywords(
                category=code,
                keyword_groups={keyword: [keyword]},
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                time_unit="week",
            )
        except Exception:
            continue
        results = result.get("results") or []
        data = results[0]["data"] if results else []
        score = _richness(data)
        if score > best_score:
            best_score = score
            best_code = code
    return best_code


def get_category_code(keyword: str, naver_client: NaverClient) -> Optional[str]:
    """캐시에 있으면 재사용, 없으면 탐지해서 캐시에 저장 후 반환."""
    cache = _load_cache()
    if keyword in cache:
        return cache[keyword]

    print(f"[카테고리 탐지] '{keyword}'가 속한 네이버쇼핑 카테고리를 찾는 중...")
    code = detect_category_code(keyword, naver_client)
    if code is None:
        print(f"[경고] '{keyword}'에 맞는 쇼핑 카테고리를 찾지 못했습니다.")
        return None

    category_name = next((name for name, c in TOP_LEVEL_CATEGORIES.items() if c == code), code)
    print(f"[카테고리 탐지] '{keyword}' → {category_name} ({code})")

    cache[keyword] = code
    _save_cache(cache)
    return code
