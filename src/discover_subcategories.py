"""세부품목 후보를 네이버쇼핑 카테고리 스코핑 트렌드로 비교해 급상승 스코어를 매긴다.

일반 검색어트렌드(단순 웹검색 기준)는 무관한 일반 검색 노이즈가 섞여 부정확할 수
있어, 각 후보가 속한 네이버쇼핑 카테고리 안에서의 검색 트렌드를 비교한다.
카테고리 코드는 category_mapper.py가 최초 1회 자동 탐지해서 캐싱해두고 재사용한다.
"""
import argparse
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, List

import yaml
from dotenv import load_dotenv

from category_mapper import get_category_code
from naver_client import NaverClient
from trend_utils import aggregate_to_monthly, trend_score

MAX_KEYWORD_GROUPS = 5  # 데이터랩 API 제약


def rank_subcategories(
    candidates: List[str],
    naver_client: NaverClient,
    lookback_days: int = 180,
    min_trend_score: float = 0.0,
) -> List[Dict[str, Any]]:
    """후보 세부품목명 리스트를 받아 급상승 스코어로 랭킹. config.yaml 없이도 호출 가능
    (web_app.py에서 사용자가 화면에서 확정한 리스트를 그대로 넘길 때 씀)."""
    end_date = date.today()
    start_date = end_date - timedelta(days=lookback_days)

    # 같은 쇼핑 카테고리에 속한 후보끼리 묶어서 한 번의 호출로 비교한다.
    by_category: Dict[str, List[str]] = defaultdict(list)
    for name in candidates:
        code = get_category_code(name, naver_client)
        if code is None:
            print(f"[경고] '{name}'의 쇼핑 카테고리를 찾지 못해 비교에서 제외합니다.")
            continue
        by_category[code].append(name)

    scored: List[Dict[str, Any]] = []
    for code, names in by_category.items():
        for i in range(0, len(names), MAX_KEYWORD_GROUPS):
            chunk = names[i : i + MAX_KEYWORD_GROUPS]
            keyword_groups = {name: [name] for name in chunk}
            result = naver_client.datalab_shopping_category_keywords(
                category=code,
                keyword_groups=keyword_groups,
                start_date=start_date.isoformat(),
                end_date=end_date.isoformat(),
                time_unit="week",
            )
            for group in result["results"]:
                monthly = aggregate_to_monthly(group["data"])
                scored.append(
                    {
                        "name": group["title"],
                        "trend_score": trend_score(monthly),
                        "latest_ratio": monthly[-1]["ratio"] if monthly else 0.0,
                        "monthly_trend": [p["ratio"] for p in monthly],
                        "monthly_periods": [p["period"] for p in monthly],
                    }
                )

    scored.sort(key=lambda item: item["trend_score"], reverse=True)

    trending = [item for item in scored if item["trend_score"] > min_trend_score]
    if not trending:
        print(
            f"[경고] 후보 세부품목 중 급상승률이 {min_trend_score}%를 넘는 항목이 없습니다. "
            "가장 점수가 높은 1개만 참고용으로 사용합니다."
        )
        return scored[:1]
    return trending


def discover_subcategories(
    category: str, config: Dict[str, Any], naver_client: NaverClient
) -> List[Dict[str, Any]]:
    candidates = config["categories"][category]["candidate_subcategories"]
    lookback_days = config.get("trend_lookback_days", 180)
    min_trend_score = config.get("min_trend_score", 0.0)
    return rank_subcategories(candidates, naver_client, lookback_days, min_trend_score)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--category", required=True)
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    load_dotenv()
    with open(args.config, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    naver_client = NaverClient()
    scored = discover_subcategories(args.category, config, naver_client)

    print(f"\n[{args.category}] 세부품목 급상승 스코어 (쇼핑 카테고리 스코핑)")
    for item in scored:
        print(f"  {item['name']:<12} 급상승률 {item['trend_score']:>6}%  최근 검색비율 {item['latest_ratio']}")


if __name__ == "__main__":
    main()
