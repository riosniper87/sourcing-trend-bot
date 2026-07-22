"""제품 언급 영상들의 댓글을 샘플링해 Claude로 장점/단점/특징 키워드를 구조화 추출한다."""
import argparse
from typing import Any, Dict, List

from dotenv import load_dotenv

from claude_client import ClaudeClient
from youtube_client import YoutubeClient

_SCHEMA = {
    "type": "object",
    "properties": {
        "pros": {
            "type": "array",
            "items": {"type": "string"},
            "description": "댓글에서 자주 언급되는 긍정 포인트, 문장 3~5개",
        },
        "cons": {
            "type": "array",
            "items": {"type": "string"},
            "description": "댓글에서 자주 언급되는 부정 포인트, 문장 2~4개",
        },
        "feature_keywords": {
            "type": "array",
            "items": {"type": "string"},
            "description": "이 제품의 특징을 나타내는 짧은 키워드 3개 (예: '무전원', '저소음')",
        },
    },
    "required": ["pros", "cons", "feature_keywords"],
    "additionalProperties": False,
}


def collect_comments(
    video_ids: List[str], youtube_client: YoutubeClient, max_total: int = 30
) -> List[str]:
    if not video_ids:
        return []
    per_video = max(1, max_total // len(video_ids))
    comments: List[str] = []
    for video_id in video_ids:
        comments += youtube_client.get_comments(video_id, max_results=per_video)
        if len(comments) >= max_total:
            break
    return comments[:max_total]


def summarize_reviews(
    product_name: str,
    video_ids: List[str],
    youtube_client: YoutubeClient,
    claude_client: ClaudeClient,
    max_comments: int = 30,
) -> Dict[str, Any]:
    comments = collect_comments(video_ids, youtube_client, max_total=max_comments)
    if not comments:
        return {"pros": [], "cons": [], "feature_keywords": [], "comment_count": 0}

    prompt = (
        f"다음은 '{product_name}' 관련 유튜브 댓글 {len(comments)}개입니다.\n\n"
        + "\n".join(f"- {c}" for c in comments)
        + "\n\n댓글을 분석해서 pros(장점 문장 3~5개), cons(단점 문장 2~4개), "
        "feature_keywords(제품 특징을 나타내는 짧은 키워드 3개)를 뽑아줘. "
        "'쿠팡파트너스', '제휴마케팅', '수수료를 제공받습니다' 같은 광고/제휴 "
        "고지문은 실제 사용자 후기가 아니니 무시하고, 실제 사용 경험이 담긴 댓글만 "
        "반영해. 댓글에 실제로 나온 내용만 반영하고, 근거 없는 내용은 만들지 마. "
        "반영할 만한 실제 후기가 하나도 없으면 pros/cons를 빈 배열로 둬."
    )
    result = claude_client.complete_json(prompt, schema=_SCHEMA, max_tokens=600)
    result["comment_count"] = len(comments)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-name", required=True)
    parser.add_argument("--video-ids", required=True, help="쉼표로 구분된 video id 목록")
    args = parser.parse_args()

    load_dotenv()
    youtube_client = YoutubeClient()
    claude_client = ClaudeClient()

    result = summarize_reviews(
        args.product_name, args.video_ids.split(","), youtube_client, claude_client
    )
    print(f"\n[{args.product_name}] 리뷰 요약 (댓글 {result['comment_count']}건 분석)")
    print("장점:", result["pros"])
    print("단점:", result["cons"])
    print("특징 키워드:", result["feature_keywords"])


if __name__ == "__main__":
    main()
