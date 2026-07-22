"""세부품목 내에서 뜨는 브랜드를 찾고, 사용자가 고른 제품만 리뷰까지 분석한다.

Phase 1 (find_hot_brands) — 저렴함, 항상 실행:
  1) 네이버 쇼핑 검색으로 실제 판매 중인 상품에서 브랜드별 대표 제품명+최저가를 추출
  2) 브랜드명으로 검색 트렌드를 비교해 정렬 (제품명 전체보다 브랜드명이 실제 검색어에
     훨씬 가까워서 데이터가 풍부함 — 정식 상품명 문자열로 비교했더니 대부분 0%로
     나오는 문제가 있었음)

Phase 2 (analyze_selected_products) — 비쌈(유튜브+Claude), 사용자가 고른 것만 실행:
  선택된 제품에 한해 유튜브 리뷰 영상을 찾고 댓글을 모아 장단점을 요약한다.
"""
import argparse
import re
from datetime import date, timedelta
from typing import Any, Dict, List

from dotenv import load_dotenv

from category_mapper import get_category_code
from claude_client import ClaudeClient
from naver_client import NaverClient
from summarize_reviews import summarize_reviews
from trend_utils import aggregate_to_monthly, trend_score
from youtube_client import YoutubeClient

_TAG_RE = re.compile(r"<[^>]+>")
_BRACKET_RE = re.compile(r"[\[【][^\]】]{1,20}[\]】]")
_NOISE_WORDS = {
    "무료배송", "정품", "공식판매처", "공식", "인증", "특가", "최저가", "당일발송",
    "리뷰이벤트", "쿠폰", "사은품", "증정", "직수입", "정식수입", "본사",
}
MAX_TREND_GROUPS = 5  # 데이터랩 API 제약


def _clean(text: str) -> str:
    text = _TAG_RE.sub("", text)
    text = _BRACKET_RE.sub("", text)
    return text.strip()


def _extract_product_name(title: str, brand: str) -> str:
    tokens = [t for t in _clean(title).split() if t not in _NOISE_WORDS]
    core = " ".join(tokens[:4]).strip()
    if brand and brand not in core:
        core = f"{brand} {core}".strip()
    return core[:30]


def extract_candidate_products(
    subcategory: str,
    naver_client: NaverClient,
    max_candidates: int = 5,
    pool_size: int = 40,
) -> List[Dict[str, Any]]:
    """네이버 쇼핑 검색 결과(실제 판매 상품)에서 브랜드당 1개씩 대표 제품명+최저가+브랜드를 뽑는다.

    상품명에 세부품목 키워드가 아예 없는 상품은 제외한다. 판매자가 노출을 노리고
    여러 카테고리 키워드를 상품명에 함께 끼워넣는 경우(예: 비데 판매자가 제목에
    "온수매트"까지 같이 넣는 경우)가 실제로 있어, 최소한의 방어 필터로 둔다.
    """
    items = naver_client.search_shop(subcategory, display=pool_size, sort="sim")

    candidates: List[Dict[str, Any]] = []
    seen_brands = set()
    for item in items:
        title = _clean(item["title"])
        if subcategory not in title:
            continue
        brand = _clean(item.get("brand") or item.get("maker") or "")
        name = _extract_product_name(item["title"], brand)
        if not name:
            continue
        dedup_key = brand or name
        if dedup_key in seen_brands:
            continue
        seen_brands.add(dedup_key)
        lprice = item.get("lprice")
        candidates.append(
            {
                "name": name,
                "brand": brand or name,
                "price": int(lprice) if lprice else None,
                "image": item.get("image") or None,
                "url": item.get("link") or None,
            }
        )
        if len(candidates) >= max_candidates:
            break
    return candidates


def rank_brands_by_trend(
    subcategory: str,
    candidates: List[Dict[str, Any]],
    naver_client: NaverClient,
    lookback_days: int = 180,
) -> List[Dict[str, Any]]:
    """대표 제품들을 브랜드명 기준으로 세부품목 카테고리 안에서 검색 트렌드 비교.

    검색 키워드는 브랜드명("SK매직")을 쓰고, 화면에 보여줄 이름은 대표 제품명
    ("SK매직 초슬림 제습기 20L")을 그대로 유지한다 — 정식 상품명 전체로 검색하면
    실제 검색 트렌드 데이터가 거의 안 잡히는데, 브랜드명은 사람들이 실제로 검색하는
    단위라 데이터가 훨씬 풍부하다.

    데이터랩 API는 한 호출에 최대 5그룹까지만 비교 가능해서, 후보가 5개를 넘으면
    5개씩 청크로 나눠 여러 번 호출한 뒤 합쳐서 정렬한다. 세부품목의 카테고리 코드는
    discover_subcategories.py가 같은 파이프라인 실행 중 이미 탐지해서 캐싱해둔 걸
    재사용하므로, 여기서는 추가 탐지 API 호출이 들지 않는다.
    """
    if not candidates:
        return []

    category_code = get_category_code(subcategory, naver_client)
    if category_code is None:
        return []

    end_date = date.today()
    start_date = end_date - timedelta(days=lookback_days)

    scored: List[Dict[str, Any]] = []
    for i in range(0, len(candidates), MAX_TREND_GROUPS):
        chunk = candidates[i : i + MAX_TREND_GROUPS]
        # groupName은 대표 제품명(표시용), 실제 검색어는 브랜드명
        keyword_groups = {c["name"]: [c["brand"]] for c in chunk}
        price_by_name = {c["name"]: c["price"] for c in chunk}
        brand_by_name = {c["name"]: c["brand"] for c in chunk}
        image_by_name = {c["name"]: c.get("image") for c in chunk}
        url_by_name = {c["name"]: c.get("url") for c in chunk}
        result = naver_client.datalab_shopping_category_keywords(
            category=category_code,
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
                    "brand": brand_by_name.get(group["title"]),
                    "trend_score": trend_score(monthly),
                    "latest_ratio": monthly[-1]["ratio"] if monthly else 0.0,
                    "monthly_trend": [p["ratio"] for p in monthly],
                    "monthly_periods": [p["period"] for p in monthly],
                    "price": price_by_name.get(group["title"]),
                    "image": image_by_name.get(group["title"]),
                    "url": url_by_name.get(group["title"]),
                }
            )

    scored.sort(key=lambda item: item["trend_score"], reverse=True)
    return scored


def find_hot_brands(
    subcategory: str,
    naver_client: NaverClient,
    top_n: int = 10,
    candidate_pool: int = 40,
    min_trend_score: float = 0.0,
) -> Dict[str, Any]:
    """Phase 1: 브랜드 트렌드만 계산 (유튜브/Claude 호출 없음 — 빠르고 무료에 가까움).

    브랜드 검색량도 특정 제품명보다는 풍부하지만 여전히 데이터가 부족해 0%로 나오는
    경우가 있다. 그래서 걸러내지 않고 top_n을 그대로 보여주되, 원래 기준
    (min_trend_score)을 넘는 것만 is_hot으로 표시해 대시보드에서 하이라이트한다.
    """
    candidates = extract_candidate_products(
        subcategory, naver_client, max_candidates=top_n, pool_size=candidate_pool
    )
    ranked = rank_brands_by_trend(subcategory, candidates, naver_client)

    top_products = [
        {**product, "is_hot": product["trend_score"] > min_trend_score}
        for product in ranked[:top_n]
    ]
    return {"candidates": candidates, "top_products": top_products}


def analyze_selected_products(
    subcategory: str,
    selected_products: List[Dict[str, Any]],
    youtube_client: YoutubeClient,
    claude_client: ClaudeClient,
    videos_per_product: int = 5,
    months_back: int = 6,
    max_comments: int = 30,
) -> List[Dict[str, Any]]:
    """Phase 2: 사용자가 고른 제품에 한해 유튜브 리뷰 영상 검색 + 댓글 기반 장단점 요약.

    selected_products는 find_hot_brands()의 top_products 중 사용자가 고른 항목들
    (name/brand/price/trend_score 등이 이미 채워진 dict)이어야 한다.

    정식 상품명("SK매직 초슬림 제습기 20L")으로 검색하면 영상은 나와도 댓글이
    거의 없거나(광고성 콘텐츠 위주) 진짜 후기가 안 잡히는 경우가 실제로 있었다.
    그래서 1차로 제품명 검색 후 pros/cons가 둘 다 비면, 2차로 "브랜드 + 세부품목"
    으로 다시 검색해 리뷰 풀을 넓힌다 — 이 경우 그 브랜드의 해당 세부품목 전반
    리뷰를 반영한 것이므로 review_scope="brand"로 표시해 대시보드에서 구분한다.

    주의: 브랜드명만 단독으로 검색하면 안 된다 — "LG전자"처럼 여러 제품군을
    가진 브랜드는 세부품목 맥락 없이 검색하면 완전히 다른 제품(TV, 프로젝터 등)
    리뷰가 잡혀서 엉뚱한 내용을 요약하는 사고가 실제로 있었다.
    """
    analyzed = []
    for product in selected_products:
        videos = youtube_client.search_videos(
            f"{product['name']} 리뷰", max_results=videos_per_product, months_back=months_back
        )
        video_ids = [v["video_id"] for v in videos]
        review_summary = summarize_reviews(
            product["name"], video_ids, youtube_client, claude_client, max_comments=max_comments
        )
        review_scope = "product"

        if not review_summary["pros"] and not review_summary["cons"]:
            brand = product.get("brand") or product["name"]
            brand_query = f"{brand} {subcategory}"
            brand_videos = youtube_client.search_videos(
                f"{brand_query} 리뷰", max_results=videos_per_product, months_back=months_back
            )
            brand_video_ids = [v["video_id"] for v in brand_videos]
            brand_summary = summarize_reviews(
                brand_query, brand_video_ids, youtube_client, claude_client, max_comments=max_comments
            )
            if brand_summary["pros"] or brand_summary["cons"]:
                videos, video_ids, review_summary = brand_videos, brand_video_ids, brand_summary
                review_scope = "brand"

        analyzed.append(
            {
                **product,
                **review_summary,
                "video_ids": video_ids,
                "review_video_count": len(videos),
                "analyzed": True,
                "review_scope": review_scope,
            }
        )
    return analyzed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subcategory", required=True)
    parser.add_argument("--top-n", type=int, default=10)
    args = parser.parse_args()

    load_dotenv()
    naver_client = NaverClient()

    result = find_hot_brands(args.subcategory, naver_client, top_n=args.top_n)

    candidate_names = [c["name"] for c in result["candidates"]]
    print(f"\n[{args.subcategory}] 네이버쇼핑 기반 후보: {candidate_names}")
    print("브랜드 검색 트렌드 기준 (🔥 = 급상승률 기준 통과):")
    if not result["top_products"]:
        print("  후보를 찾지 못했습니다.")
    for product in result["top_products"]:
        price = f"{product['price']:,}원" if product.get("price") else "가격 미상"
        mark = "🔥" if product.get("is_hot") else "  "
        print(f"  {mark} {product['name']:<25} 급상승률 {product['trend_score']:>6}%  {price}")


if __name__ == "__main__":
    main()
