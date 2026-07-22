"""파이프라인 결과를 대화형 HTML 대시보드로 조립해 reports/ 아래 저장한다."""
import json
import os
from datetime import date
from typing import Any, Dict, List

_TEMPLATE_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "templates", "dashboard_template.html"
)


def _period_to_month_label(period: str) -> str:
    """'2026-06-01' 같은 period 문자열을 'N월' 라벨로 변환. 실패하면 원본 반환."""
    try:
        month = int(period.split("-")[1])
        return f"{month}월"
    except (IndexError, ValueError):
        return period


def _format_growth(score: float) -> str:
    return f"{score:+.0f}%"


def _format_price(price: Any) -> str:
    if not price:
        return ""
    return f"{int(price):,}원"


def _build_discovery(subcategory_results: List[Dict[str, Any]], lookback_days: int) -> List[Dict[str, Any]]:
    months = max(1, round(lookback_days / 30))
    discovery = []
    for sub in subcategory_results:
        discovery.append(
            {
                "id": sub["name"],
                "title": sub["name"],
                "growth": _format_growth(sub["trend_score"]),
                "growthLabel": f"최근 {months}개월 네이버 검색 트렌드 증가",
                "why": sub.get("reason_summary", ""),
                "sources": [
                    {"label": "네이버 데이터랩", "type": "nv"},
                    {"label": f"유튜브 영상 {sub.get('youtube_mention_count', 0)}건", "type": "yt"},
                ],
            }
        )
    return discovery


def _build_items(subcategory_results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items = []
    for sub in subcategory_results:
        products = []
        for p in sub["top_products"]:
            analyzed = bool(p.get("analyzed"))
            source = ""
            if analyzed:
                source = f"유튜브 댓글 {p.get('comment_count', 0)}건 분석 기반 요약"
                if p.get("review_scope") == "brand":
                    source += " (모델별 리뷰가 부족해 브랜드 전체 리뷰 기준으로 분석함)"
            products.append(
                {
                    "name": p["name"],
                    "price": _format_price(p.get("price")),
                    "trendPct": _format_growth(p.get("trend_score", 0.0)),
                    "trend": p.get("monthly_trend", []),
                    "pros": p.get("pros", []),
                    "cons": p.get("cons", []),
                    "keywords": p.get("feature_keywords", []),
                    "source": source,
                    "isHot": bool(p.get("is_hot")),
                    "analyzed": analyzed,
                    "image": p.get("image"),
                    "url": p.get("url"),
                }
            )
        items.append(
            {
                "id": sub["name"],
                "name": sub["name"],
                "overviewTrend": sub.get("monthly_trend", []),
                "overviewDesc": sub.get("reason_summary", ""),
                "keywords": sub.get("keywords", []),
                "products": products,
            }
        )
    return items


def _resolve_months(subcategory_results: List[Dict[str, Any]]) -> List[str]:
    for sub in subcategory_results:
        periods = sub.get("monthly_periods")
        if periods:
            return [_period_to_month_label(p) for p in periods]
    return []


def build_dashboard(
    category: str,
    subcategory_results: List[Dict[str, Any]],
    output_dir: str,
    lookback_days: int = 180,
) -> str:
    os.makedirs(output_dir, exist_ok=True)
    today = date.today().isoformat()

    discovery = _build_discovery(subcategory_results, lookback_days)
    items = _build_items(subcategory_results)
    months = _resolve_months(subcategory_results)

    with open(_TEMPLATE_PATH, encoding="utf-8") as f:
        template = f.read()

    html = (
        template.replace("__CATEGORY__", category)
        .replace("__GENERATED_DATE__", today)
        .replace("__MONTHS_JSON__", json.dumps(months, ensure_ascii=False))
        .replace("__DISCOVERY_JSON__", json.dumps(discovery, ensure_ascii=False))
        .replace("__ITEMS_JSON__", json.dumps(items, ensure_ascii=False))
    )

    path = os.path.join(output_dir, f"{today}_{category}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    return path
