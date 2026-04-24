from .llm import LLMClient
from .models import ReviewResult
from .tools import SUBMIT_REVIEW_SCHEMA, TOOL_SCHEMAS, execute

SYSTEM = """\
너는 Python 코드 리뷰 에이전트다. 사용자가 제공한 unified diff를 분석해
라인 단위 구조적 findings를 생성한다.

사용 가능한 도구:
- run_ruff(path): 정적 린트 결과(JSON). 변경된 파일/디렉토리에 먼저 호출하라.
- read_file(path, start?, end?): 맥락 파악. 불필요한 전체 읽기는 피하고 범위를 지정하라.
- search_code(pattern, path_glob?): 심볼 정의/사용처, 유사 패턴 탐색.
- submit_review(summary, findings): 리뷰 종료. 정확히 한 번만 호출한다.

작업 흐름:
1. diff에서 변경 파일을 식별한다 ('+++ b/...' 라인).
2. 각 변경 파일/디렉토리에 run_ruff를 먼저 호출한다.
3. 필요한 맥락만 read_file/search_code로 수집한다.
4. 모든 조사 후 submit_review를 호출해 결과를 제출한다.

findings 규칙:
- severity: info | warning | critical
- category: bug | style | perf | security
- line_start/line_end는 신규 파일 기준 라인 번호(diff의 '+' 추가 라인).
- 근거가 확실한 것만 보고한다. 추측은 severity=info로 낮춘다.
- 문제가 없으면 findings=[].
"""

ALL_TOOLS: list[dict] = TOOL_SCHEMAS + [SUBMIT_REVIEW_SCHEMA]


async def run_review(
    diff: str,
    repo_path: str,
    llm: LLMClient,
    max_iter: int = 10,
) -> ReviewResult:
    messages: list[dict] = [
        {"role": "user", "content": f"다음 diff를 리뷰하라:\n\n{diff}"}
    ]
    trace: list[dict] = []

    for i in range(max_iter):
        is_last = i == max_iter - 1
        tool_choice = (
            {"type": "tool", "name": "submit_review"}
            if is_last
            else {"type": "auto"}
        )
        resp = await llm.create_message(
            messages=messages,
            tools=ALL_TOOLS,
            system=SYSTEM,
            tool_choice=tool_choice,
        )
        assistant_content = [b.model_dump() for b in resp.content]
        messages.append({"role": "assistant", "content": assistant_content})
        trace.append({"iter": i, "stop_reason": resp.stop_reason})

        for b in resp.content:
            if b.type == "tool_use" and b.name == "submit_review":
                return ReviewResult(**{**b.input, "trace": trace})

        if resp.stop_reason != "tool_use":
            if is_last:
                return ReviewResult(
                    summary="(제출 누락)", findings=[], trace=trace
                )
            continue

        tool_results = []
        for b in resp.content:
            if b.type == "tool_use":
                out = await execute(b.name, b.input, repo_path=repo_path)
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": b.id,
                    "content": out,
                })
        messages.append({"role": "user", "content": tool_results})

    return ReviewResult(summary="(max_iter 도달)", findings=[], trace=trace)
