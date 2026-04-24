import os
from dotenv import load_dotenv
from fastapi import Depends, FastAPI

from .agent import run_review
from .llm import AnthropicClient, LLMClient
from .models import ReviewRequest, ReviewResult

load_dotenv()

app = FastAPI(title="Code Review Agent")


def get_llm() -> LLMClient:
    return AnthropicClient(api_key=os.environ["ANTHROPIC_API_KEY"])


@app.post(
    "/api/v1/reviews",
    response_model=ReviewResult,
    summary="Review a unified diff",
    description=(
        "Unified diff와 리포지토리 로컬 경로를 받아, ruff 정적 분석과 LLM 추론을 결합해 "
        "라인 단위 구조적 findings(JSON)를 반환한다. 서버는 repo_path에 체크아웃된 작업 "
        "트리를 파일 시스템으로 직접 읽는다."
    ),
)
async def review(req: ReviewRequest, llm: LLMClient = Depends(get_llm)) -> ReviewResult:
    return await run_review(req.diff, req.repo_path, llm=llm)
