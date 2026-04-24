# Code Review Agent

Python 코드 리뷰 에이전트. Unified diff + 리포지토리 로컬 경로를 받아 `ruff`(정적 규칙)와 Anthropic Claude(LLM 추론)를 결합해 라인 단위 구조적 findings JSON을 반환한다.

- 커스텀 tool-use 루프 (LangChain/LangGraph 미채택 — [`docs/roadmap.md`](docs/roadmap.md) §4 참조)
- 터미널 `submit_review` 도구를 `tool_choice`로 강제해 확정적 구조화 출력
- Phase 1 MVP 스펙: [`docs/code-review-agent.md`](docs/code-review-agent.md)

## 아키텍처

```mermaid
flowchart LR
    C[POST /api/v1/reviews<br/>diff + repo_path] --> R[run_review]
    R <-->|iter 루프| L[Claude]
    L -. tool_use .-> T{tools}
    T --> RF[run_ruff]
    T --> RD[read_file]
    T --> SC[search_code]
    L -->|submit_review<br/>terminal| O[ReviewResult JSON]
```

## Quick start

```bash
uv sync
cp .env.example .env   # ANTHROPIC_API_KEY 채우기
uv run uvicorn app.main:app --reload --port 8000
```

## 요청/응답 예시

```bash
DIFF=$(git diff HEAD~1 HEAD)
curl -s -X POST http://localhost:8000/api/v1/reviews \
  -H 'content-type: application/json' \
  -d "$(jq -n --arg d "$DIFF" --arg r "$PWD" '{diff:$d, repo_path:$r}')"
```

응답:

```json
{
  "summary": "변경된 파일 2개를 리뷰했다. 1개의 경고를 발견.",
  "findings": [
    {
      "file": "app/tools.py",
      "line_start": 3,
      "line_end": 3,
      "severity": "warning",
      "category": "style",
      "message": "unused import: os",
      "suggestion": "`import os` 제거"
    }
  ],
  "trace": [
    {"iter": 0, "stop_reason": "tool_use"},
    {"iter": 1, "stop_reason": "tool_use"}
  ]
}
```

## 개발

```bash
uv run pytest -v
uv run ruff check app/ tests/
```

## 상태

Phase 1 MVP 완료 상태. 다음 단계(관측성·재시도·멀티 프로바이더·evals·GitHub Action 등)는 [`docs/roadmap.md`](docs/roadmap.md) §3 참조.
