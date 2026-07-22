"""로컬 웹 UI: 대품목 입력 → 세부품목 후보 검토/추가 → 브랜드 트렌드 미리보기+제품 선택 → 리포트 생성.

사용법: .venv/bin/python web_app.py  (기본 http://127.0.0.1:5001)
"""
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import yaml
from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, send_from_directory

import main as pipeline
from claude_client import ClaudeClient
from discover_candidates import discover_candidate_subcategories, filter_candidates_with_llm
from naver_client import NaverClient

load_dotenv()

PROJECT_ROOT = Path(__file__).parent
REPORTS_DIR = PROJECT_ROOT / "reports"
CONFIG_PATH = PROJECT_ROOT / "config.yaml"

app = Flask(__name__, template_folder=str(PROJECT_ROOT / "src" / "templates"))


def _load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


@app.route("/")
def index():
    return render_template("web_index.html")


@app.route("/discover", methods=["POST"])
def discover():
    category = request.form["category"].strip()
    naver_client = NaverClient()
    claude_client = ClaudeClient()

    discovered = discover_candidate_subcategories(category, naver_client)
    # 자동 발굴은 대품목명 검색 결과에 딸려온 무관한 카테고리도 섞어서 뽑으므로
    # (예: '욕실가전' 검색에 '선풍기'가 섞여 들어옴) LLM으로 한 번 걸러낸다.
    discovered = filter_candidates_with_llm(category, discovered, claude_client)

    config = _load_config()
    curated = config.get("categories", {}).get(category, {}).get("candidate_subcategories", [])

    # 기존에 수동 큐레이션된 건 이미 사람이 확인한 거라 필터 없이 그대로 합친다 (순서 유지, 중복 제거)
    candidates = list(dict.fromkeys(curated + discovered))

    return render_template("web_review.html", category=category, candidates=candidates)


@app.route("/preview", methods=["POST"])
def preview():
    category = request.form["category"].strip()
    selected = request.form.getlist("selected")
    custom_raw = request.form.get("custom", "")
    custom = [s.strip() for s in custom_raw.split(",") if s.strip()]

    subcategory_names = list(dict.fromkeys(selected + custom))
    if not subcategory_names:
        return "선택된 세부품목이 없습니다. 뒤로 가서 최소 1개 이상 선택하거나 추가해주세요.", 400

    # Phase 1만 실행 — 유튜브/Claude 리뷰 분석 없이 세부품목+브랜드 트렌드만 빠르게 계산
    _, subcategory_results = pipeline.discover_brand_trends(category, subcategory_names=subcategory_names)

    return render_template(
        "web_preview.html",
        category=category,
        subcategory_names=subcategory_names,
        subcategories=subcategory_results,
    )


@app.route("/generate", methods=["POST"])
def generate():
    category = request.form["category"].strip()
    subcategory_names = request.form.getlist("subcategories")
    product_keys = request.form.getlist("products")  # "세부품목::제품명" 형태

    if not subcategory_names:
        return "세부품목 정보가 없습니다. 처음부터 다시 시도해주세요.", 400

    selected_products = defaultdict(list)
    for key in product_keys:
        if "::" not in key:
            continue
        sub_name, product_name = key.split("::", 1)
        selected_products[sub_name].append(product_name)

    # Phase 1을 다시 계산한다 (네이버 API만 쓰므로 저렴함) — 미리보기 화면 상태를 서버에
    # 들고 있지 않아도 되게, 확정된 세부품목 리스트로 재실행 후 선택된 제품만 Phase 2.
    report_path = pipeline.run(
        category,
        subcategory_names=subcategory_names,
        selected_products=dict(selected_products) or None,
    )
    filename = Path(report_path).name
    return redirect(f"/reports/{filename}")


@app.route("/reports/<path:filename>")
def serve_report(filename):
    return send_from_directory(REPORTS_DIR, filename)


if __name__ == "__main__":
    # 5000번은 macOS AirPlay 수신기가 기본으로 쓰는 포트라 겹치면 403이 남 (흔한 이슈).
    app.run(debug=True, port=5001)
