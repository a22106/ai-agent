import asyncio
import re
from pathlib import Path
from typing import Callable

TOOLS: dict[str, Callable] = {}
TOOL_SCHEMAS: list[dict] = []

MAX_SEARCH_HITS = 50
MAX_READ_LINES = 2000


class ToolError(Exception):
    pass


def tool(schema: dict):
    def deco(fn: Callable):
        TOOLS[schema["name"]] = fn
        TOOL_SCHEMAS.append(schema)
        return fn
    return deco


def _safe_path(repo_path: str, user_path: str) -> Path:
    repo = Path(repo_path).resolve()
    if not repo.is_dir():
        raise ToolError(f"repo_path is not a directory: {repo_path}")
    candidate = (repo / user_path).resolve()
    try:
        candidate.relative_to(repo)
    except ValueError:
        raise ToolError(f"path escapes repo: {user_path}")
    return candidate


@tool({
    "name": "read_file",
    "description": (
        "리포지토리 내부 파일의 내용을 읽는다. path는 repo_path 기준 상대 경로. "
        "start/end(1-based 포함 범위)를 지정하면 해당 라인만, 생략하면 전체를 반환한다. "
        "파일이 2000라인을 넘으면 범위 지정이 강제된다. 반환 포맷: '라인번호: 내용' 한 줄씩."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "repo_path 기준 상대 경로"},
            "start": {"type": "integer", "minimum": 1},
            "end": {"type": "integer", "minimum": 1},
        },
        "required": ["path"],
    },
})
async def read_file(path: str, start: int | None = None, end: int | None = None) -> str:
    p = Path(path)
    if not p.is_file():
        raise ToolError(f"not a file: {path}")
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    total = len(lines)
    if start is None and end is None:
        if total > MAX_READ_LINES:
            raise ToolError(
                f"file has {total} lines (>{MAX_READ_LINES}); specify start/end"
            )
        s, e = 1, total
    else:
        s = start or 1
        e = end or total
        if s > total:
            return ""
        e = min(e, total)
    out = [f"{i}: {lines[i - 1]}" for i in range(s, e + 1)]
    return "\n".join(out)


@tool({
    "name": "search_code",
    "description": (
        "리포지토리에서 정규식 패턴을 검색한다. 심볼 정의·사용처나 유사 코드 패턴을 조사할 때 사용. "
        f"최대 {MAX_SEARCH_HITS}건만 반환한다. path_glob로 범위를 좁힐 수 있다(예: 'app/**/*.py'). "
        "반환 포맷: '상대경로:라인번호: 매칭라인' 한 줄씩."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "pattern": {"type": "string", "description": "Python 정규식"},
            "path_glob": {
                "type": "string",
                "description": "검색 범위 glob. 예: 'app/**/*.py'",
            },
        },
        "required": ["pattern"],
    },
})
async def search_code(
    pattern: str,
    path_glob: str | None = None,
    *,
    repo_root: Path,
) -> str:
    if path_glob and ".." in path_glob:
        raise ToolError("'..' not allowed in path_glob")
    try:
        regex = re.compile(pattern)
    except re.error as e:
        raise ToolError(f"bad regex: {e}") from e

    glob = path_glob or "**/*"
    hits: list[str] = []
    for p in repo_root.glob(glob):
        if not p.is_file():
            continue
        try:
            p.relative_to(repo_root)
        except ValueError:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = p.relative_to(repo_root)
        for lineno, line in enumerate(text.splitlines(), start=1):
            if regex.search(line):
                hits.append(f"{rel}:{lineno}: {line}")
                if len(hits) >= MAX_SEARCH_HITS:
                    return "\n".join(hits)
    return "\n".join(hits)


@tool({
    "name": "run_ruff",
    "description": (
        "지정 경로에 대해 `ruff check --output-format json`을 실행하고 결과 JSON 문자열을 반환한다. "
        "diff에서 변경된 파일·디렉토리에 먼저 호출하라. path는 파일 또는 디렉토리 모두 허용."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "repo_path 기준 상대 경로(파일 또는 디렉토리)",
            },
        },
        "required": ["path"],
    },
})
async def run_ruff(path: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        "uv", "run", "ruff", "check", "--output-format", "json", path,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    out = stdout.decode("utf-8", errors="replace").strip()
    if not out and proc.returncode not in (0, 1):
        err = stderr.decode("utf-8", errors="replace").strip()
        raise ToolError(f"ruff failed (exit {proc.returncode}): {err}")
    return out or "[]"


SUBMIT_REVIEW_SCHEMA: dict = {
    "name": "submit_review",
    "description": (
        "리뷰가 끝났으면 이 도구를 정확히 한 번 호출해 최종 결과를 제출한다. "
        "findings에는 발견한 모든 문제를 담고, 문제가 없다면 빈 배열이다. "
        "summary는 2-4문장. 이 도구를 호출하면 에이전트 루프가 종료된다."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "findings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "file": {"type": "string"},
                        "line_start": {"type": "integer", "minimum": 1},
                        "line_end": {"type": "integer", "minimum": 1},
                        "severity": {
                            "type": "string",
                            "enum": ["info", "warning", "critical"],
                        },
                        "category": {
                            "type": "string",
                            "enum": ["bug", "style", "perf", "security"],
                        },
                        "message": {"type": "string"},
                        "suggestion": {"type": "string"},
                    },
                    "required": [
                        "file",
                        "line_start",
                        "line_end",
                        "severity",
                        "category",
                        "message",
                    ],
                },
            },
        },
        "required": ["summary", "findings"],
    },
}


async def execute(name: str, args: dict, *, repo_path: str) -> str:
    fn = TOOLS.get(name)
    if fn is None:
        return f"error: unknown tool: {name}"
    try:
        repo_root = Path(repo_path).resolve(strict=True)
        if not repo_root.is_dir():
            return f"error: repo_path is not a directory: {repo_path}"

        call_args = dict(args)
        if "path" in call_args:
            call_args["path"] = str(_safe_path(repo_path, call_args["path"]))
        if name == "search_code":
            call_args["repo_root"] = repo_root

        result = fn(**call_args)
        if asyncio.iscoroutine(result):
            result = await result
    except ToolError as e:
        return f"error: {e}"
    except FileNotFoundError as e:
        return f"error: {e}"
    except Exception as e:
        return f"error: {type(e).__name__}: {e}"
    return str(result)
