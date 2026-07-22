"""세부품목이 왜 뜨고 있는지 + 연관 검색어 5개를 뉴스/블로그 스니펫 기반으로 Claude가 함께 추출."""
import argparse
import re
from typing import Any, Dict

from dotenv import load_dotenv

from claude_client import ClaudeClient
from naver_client import NaverClient

_TAG_RE = re.compile(r"<[^>]+>")

_SCHEMA = {
    "type": "object",
    "properties": {
        "reason_summary": {
            "type": "string",
            "description": "왜 요즘 뜨고 있는지 2~3문장 요약",
        },
        "keywords": {
            "type": "array",
            "items": {"type": "string"},
            "description": "이 세부품목과 자주 함께 언급되는 연관 검색어 5개",
        },
    },
    "required": ["reason_summary", "keywords"],
    "additionalProperties": False,
}


def _clean(text: str) -> str:
    return _TAG_RE.sub("", text).strip()


def explain_trend(
    subcategory: str,
    naver_client: NaverClient,
    claude_client: ClaudeClient,
    display: int = 5,
) -> Dict[str, Any]:
    news_items = naver_client.search_news(subcategory, display=display, sort="date")
    blog_items = naver_client.search_blog(subcategory, display=display, sort="sim")

    snippets = []
    for item in news_items + blog_items:
        title = _clean(item["title"])
        desc = _clean(item["description"])
        snippets.append(f"- {title}: {desc}")

    if not snippets:
        return {"reason_summary": "관련 뉴스/블로그 자료를 찾지 못했습니다.", "keywords": []}

    prompt = (
        f"다음은 '{subcategory}' 관련 최근 뉴스/블로그 스니펫입니다.\n\n"
        + "\n".join(snippets)
        + "\n\n위 자료를 바탕으로 아래 두 가지를 만들어줘:\n"
        "1) reason_summary: 이 세부품목이 요즘 왜 뜨고 있는지 "
        "(계절성, 규제 변화, 셀럽/SNS 언급, 가격 이슈 등 관점에서) 2~3문장. "
        "근거가 부족하면 추측이라고 명시.\n"
        "2) keywords: 이 세부품목과 자주 함께 언급되는 연관 검색어 5개. "
        "스니펫에 실제로 등장한 표현 위주로, 지어내지 말 것."
    )
    return claude_client.complete_json(prompt, schema=_SCHEMA, max_tokens=500)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--subcategory", required=True)
    args = parser.parse_args()

    load_dotenv()
    naver_client = NaverClient()
    claude_client = ClaudeClient()

    result = explain_trend(args.subcategory, naver_client, claude_client)
    print(f"\n[{args.subcategory}] 트렌드 사유 요약\n{result['reason_summary']}")
    print(f"\n연관 검색어: {', '.join(result['keywords'])}")


if __name__ == "__main__":
    main()
