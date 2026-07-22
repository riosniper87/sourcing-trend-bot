"""대품목명으로 네이버쇼핑을 넓게 검색해 실제 세부품목 후보를 자동 제안한다.

방식: "욕실가전" 같은 대품목명으로 shop.json을 넓게 검색하면, 결과 상품마다
네이버가 이미 분류해둔 category1~category4(대/중/소/세분류)가 붙어 있다. 이
category3/4 값을 모아서 자주 나오는 걸 세부품목 후보로 제안한다 — 상품 제목을
정규식으로 파싱하는 것보다 훨씬 깨끗한 신호 (네이버 자체 분류 체계를 그대로 씀).

완벽하진 않다: 대품목명 검색 결과에 노이즈가 섞이면 후보도 같이 섞인다. 그래서
자동 제안 결과를 바로 쓰지 않고 사람이 한 번 확인/추가하는 단계(web_app.py)를 둔다.
"""
import argparse
from collections import Counter
from typing import List

from dotenv import load_dotenv

from claude_client import ClaudeClient
from naver_client import NaverClient

_FILTER_SCHEMA = {
    "type": "object",
    "properties": {
        "relevant": {
            "type": "array",
            "items": {"type": "string"},
            "description": "대품목에 실제로 속하는 세부품목만, 입력에 있던 이름 그대로 골라서 나열",
        }
    },
    "required": ["relevant"],
    "additionalProperties": False,
}


def discover_candidate_subcategories(
    category: str,
    naver_client: NaverClient,
    pool_size: int = 100,
    top_n: int = 15,
) -> List[str]:
    items = naver_client.search_shop(category, display=pool_size, sort="sim")

    counter: Counter = Counter()
    for item in items:
        for level in ("category4", "category3"):
            name = (item.get(level) or "").strip()
            if not name or name == category:
                continue
            counter[name] += 1

    return [name for name, _ in counter.most_common(top_n)]


def filter_candidates_with_llm(
    category: str, candidates: List[str], claude_client: ClaudeClient
) -> List[str]:
    """네이버쇼핑 category3/4 집계는 대품목명 검색 결과에 딸려온 무관한 카테고리도
    섞어서 뽑는다 (예: '욕실가전' 검색에 '선풍기'가 섞여 들어옴). Claude에게 대품목
    맥락에서 실제로 말이 되는 것만 걸러달라고 한다. 호출 실패 시 원본 리스트를
    그대로 반환해서 발굴 자체가 막히지 않게 한다.
    """
    if not candidates:
        return candidates

    prompt = (
        f"'{category}' 대품목의 세부품목(하위 카테고리) 후보 목록이다:\n"
        + "\n".join(f"- {c}" for c in candidates)
        + f"\n\n이 중에서 '{category}' 매장/카테고리에서 통상적으로 같이 판매되거나 "
        f"쓰이는 품목은 남기고, 명백히 무관한 일반 카테고리만 제외해줘. "
        f"예를 들어 '욕실가전'이면 '선풍기'나 '냉장고'처럼 욕실과 아무 상관 없는 "
        f"일반 가전만 제외하고, 제습기·환풍기·히터처럼 욕실에서도 흔히 쓰이는 "
        f"가전은 남긴다. 애매하면 제외하지 말고 남겨라 (과도하게 걸러내지 말 것). "
        "이름은 입력에 있던 표현 그대로 유지하고, 지어내거나 바꾸지 마."
    )
    try:
        result = claude_client.complete_json(prompt, schema=_FILTER_SCHEMA, max_tokens=500)
    except Exception as e:
        print(f"[경고] LLM 필터링 실패, 원본 후보 그대로 사용: {e}")
        return candidates

    relevant = set(result.get("relevant", []))
    filtered = [c for c in candidates if c in relevant]
    return filtered or candidates


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--category", required=True)
    parser.add_argument("--top-n", type=int, default=15)
    parser.add_argument("--no-llm-filter", action="store_true", help="LLM 필터링 건너뛰기")
    args = parser.parse_args()

    load_dotenv()
    naver_client = NaverClient()
    candidates = discover_candidate_subcategories(args.category, naver_client, top_n=args.top_n)

    print(f"\n[{args.category}] 자동 발굴된 세부품목 후보 (LLM 필터링 전) {len(candidates)}개")
    for name in candidates:
        print(f"  - {name}")

    if not args.no_llm_filter:
        claude_client = ClaudeClient()
        filtered = filter_candidates_with_llm(args.category, candidates, claude_client)
        print(f"\n[{args.category}] LLM 필터링 후 {len(filtered)}개")
        for name in filtered:
            print(f"  - {name}")


if __name__ == "__main__":
    main()
