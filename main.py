"""소싱 트렌드 분석 파이프라인 오케스트레이션.

Phase 1 (discover_brand_trends) — 저렴함: 세부품목 랭킹 + 트렌드 사유 + 브랜드별
검색 트렌드까지 계산. 유튜브 리뷰/Claude 요약은 하지 않는다.
Phase 2 (generate_report) — 비쌈: 선택된 제품만 유튜브 댓글 기반 장단점 분석 후
최종 대시보드 생성.

사용법 (CLI, 두 단계를 한번에): python main.py --category 욕실가전
"""
import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).parent / "src"))

import yaml
from dotenv import load_dotenv

from build_dashboard import build_dashboard
from claude_client import ClaudeClient
from discover_subcategories import discover_subcategories, rank_subcategories
from explain_trend import explain_trend
from find_hot_products import analyze_selected_products, find_hot_brands
from naver_client import NaverClient
from youtube_client import YoutubeClient


def discover_brand_trends(
    category: str,
    config_path: str = "config.yaml",
    subcategory_names: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Phase 1: 세부품목 랭킹 + 트렌드 사유 + 브랜드 트렌드. 리뷰 분석은 하지 않는다.

    subcategory_names를 넘기면 config.yaml의 candidate_subcategories 대신 그
    리스트로 바로 랭킹한다 (web_app.py가 사용자 확정 리스트로 호출할 때 사용).
    반환: (config, subcategory_results). top_products는 아직 리뷰 미분석 상태
    (pros/cons 없음, is_hot 플래그만 있음).
    """
    load_dotenv()
    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    naver_client = NaverClient()
    youtube_client = YoutubeClient()
    claude_client = ClaudeClient()

    if subcategory_names:
        # 사용자가 화면에서 직접 확정한 리스트 — 하루 처리 개수 상한은 적용하지 않는다
        # (그 상한은 config.yaml 자동배치용 쿼터 보호 장치라, 사람이 이미 골랐으면 다 처리).
        scored_subs = rank_subcategories(
            subcategory_names,
            naver_client,
            lookback_days=config.get("trend_lookback_days", 180),
            min_trend_score=config.get("min_trend_score", 0.0),
        )
    else:
        scored_subs = discover_subcategories(category, config, naver_client)
        max_per_day = config.get("max_subcategories_per_day", 5)
        scored_subs = scored_subs[:max_per_day]

    shop_config = config.get("naver_shop", {})
    yt_config = config.get("youtube", {})
    min_trend_score = config.get("min_trend_score", 0.0)

    subcategory_results = []
    for sub in scored_subs:
        print(f"\n=== {sub['name']} 처리 중 (Phase 1: 트렌드) ===")
        trend_info = explain_trend(sub["name"], naver_client, claude_client)
        youtube_mention_count = youtube_client.count_videos(
            sub["name"], months_back=yt_config.get("months_back", 6)
        )
        hot = find_hot_brands(
            sub["name"],
            naver_client,
            top_n=yt_config.get("top_products_per_subcategory", 10),
            candidate_pool=shop_config.get("candidate_pool_size", 40),
            min_trend_score=min_trend_score,
        )
        subcategory_results.append(
            {
                **sub,
                **trend_info,
                "youtube_mention_count": youtube_mention_count,
                "top_products": hot["top_products"],
            }
        )

    return config, subcategory_results


def generate_report(
    category: str,
    config: Dict[str, Any],
    subcategory_results: List[Dict[str, Any]],
    selected_products: Optional[Dict[str, List[str]]] = None,
) -> str:
    """Phase 2: selected_products에 지정된 제품만 리뷰 분석 후 최종 대시보드 생성.

    selected_products: {세부품목명: [제품명, ...]}. None이면 세부품목별로 is_hot인
    제품을 자동으로 골라 분석한다 (CLI 기본 동작).
    """
    load_dotenv()
    youtube_client = YoutubeClient()
    claude_client = ClaudeClient()
    comment_config = config.get("comments", {})
    yt_config = config.get("youtube", {})
    lookback_days = config.get("trend_lookback_days", 180)

    final_results = []
    for sub in subcategory_results:
        if selected_products is not None:
            wanted = set(selected_products.get(sub["name"], []))
            to_analyze = [p for p in sub["top_products"] if p["name"] in wanted]
        else:
            to_analyze = [p for p in sub["top_products"] if p.get("is_hot")]

        print(f"\n=== {sub['name']} 처리 중 (Phase 2: 리뷰 분석 {len(to_analyze)}개) ===")
        analyzed = analyze_selected_products(
            sub["name"],
            to_analyze,
            youtube_client,
            claude_client,
            videos_per_product=yt_config.get("videos_per_product", 5),
            months_back=yt_config.get("months_back", 6),
            max_comments=comment_config.get("max_per_video", 30),
        )

        analyzed_names = {p["name"] for p in analyzed}
        merged = analyzed + [p for p in sub["top_products"] if p["name"] not in analyzed_names]
        merged.sort(key=lambda p: p["trend_score"], reverse=True)

        final_results.append({**sub, "top_products": merged})

    output_dir = config.get("report", {}).get("output_dir", "reports")
    report_path = build_dashboard(category, final_results, output_dir, lookback_days=lookback_days)
    print(f"\n대시보드 저장 완료: {report_path}")
    return report_path


def run(
    category: str,
    config_path: str = "config.yaml",
    subcategory_names: Optional[List[str]] = None,
    selected_products: Optional[Dict[str, List[str]]] = None,
) -> str:
    """Phase 1 + Phase 2를 한번에 실행 (CLI 기본 경로).

    selected_products를 안 주면 세부품목별 급상승(is_hot) 제품만 자동으로 리뷰
    분석한다. web_app.py는 사용자가 화면에서 고른 selected_products를 직접 넘긴다.
    """
    config, subcategory_results = discover_brand_trends(category, config_path, subcategory_names)
    return generate_report(category, config, subcategory_results, selected_products)


def main():
    parser = argparse.ArgumentParser(description="소싱 트렌드 분석 파이프라인")
    parser.add_argument("--category", required=True, help="config.yaml에 정의된 대품목명")
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()
    run(args.category, args.config)


if __name__ == "__main__":
    main()
