"""네이버 데이터랩 검색어트렌드 결과에서 급상승 스코어를 계산하는 공용 유틸."""
from collections import defaultdict
from typing import Any, Dict, List


def aggregate_to_monthly(data_points: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """주간(week) 시계열을 월별 평균으로 묶는다. period는 'YYYY-MM-DD' 형식 가정.

    데이터랩 API를 timeUnit=month로 직접 호출하는 건 실제로 검증이 안 돼 있어서
    (week만 실 API 응답으로 확인됨), week로 받은 뒤 여기서 월별로 집계한다.
    """
    buckets: Dict[str, List[float]] = defaultdict(list)
    for point in data_points:
        month_key = point["period"][:7]  # "YYYY-MM"
        buckets[month_key].append(point["ratio"])
    return [
        {"period": f"{month_key}-01", "ratio": sum(ratios) / len(ratios)}
        for month_key, ratios in sorted(buckets.items())
    ]


def trend_score(data_points: List[Dict[str, Any]]) -> float:
    """기간 전반부 대비 후반부 평균 검색비율 증가율(%)을 급상승 스코어로 사용."""
    ratios = [point["ratio"] for point in data_points]
    if len(ratios) < 2:
        return 0.0
    mid = len(ratios) // 2
    past_avg = sum(ratios[:mid]) / mid if mid else 0
    recent_avg = sum(ratios[mid:]) / (len(ratios) - mid)
    if past_avg == 0:
        return 0.0 if recent_avg == 0 else 100.0
    return round((recent_avg - past_avg) / past_avg * 100, 1)
