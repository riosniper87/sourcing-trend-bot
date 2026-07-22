import json
import os
from typing import Any, Dict

from anthropic import Anthropic


class ClaudeClient:
    def __init__(self, api_key: str = None, model: str = None):
        self.client = Anthropic(api_key=api_key or os.environ["ANTHROPIC_API_KEY"])
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")

    def complete(self, prompt: str, max_tokens: int = 1024, system: str = None) -> str:
        message = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system or "",
            thinking={"type": "disabled"},
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(
            block.text for block in message.content if block.type == "text"
        )

    def complete_json(
        self, prompt: str, schema: Dict[str, Any], max_tokens: int = 1024, system: str = None
    ) -> Dict[str, Any]:
        """schema(json_schema)에 맞는 JSON을 강제해서 파싱까지 해서 반환.

        thinking을 명시적으로 끈다 — 안 끄면 Sonnet 5는 기본으로 adaptive thinking이
        켜지는데, 단순 구조화 추출 작업에서 추론이 max_tokens 예산을 다 먹어버려서
        정작 JSON 텍스트를 못 내놓는 경우가 실제로 있었다 (text 블록 없이 응답 종료).
        """
        message = self.client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system or "",
            thinking={"type": "disabled"},
            messages=[{"role": "user", "content": prompt}],
            output_config={"format": {"type": "json_schema", "schema": schema}},
        )
        text_blocks = [block.text for block in message.content if block.type == "text"]
        if not text_blocks:
            raise RuntimeError(
                f"Claude 응답에 text 블록이 없습니다 (stop_reason={message.stop_reason}). "
                "max_tokens를 늘리거나 프롬프트를 확인하세요."
            )
        return json.loads(text_blocks[0])
