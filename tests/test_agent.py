import pytest
from unittest.mock import AsyncMock

from app.agent import run_review
from app.models import Category, Severity


class Block:
    def __init__(self, type, **kw):
        self.type = type
        self.__dict__.update(kw)

    def model_dump(self):
        return {**self.__dict__}


class Resp:
    def __init__(self, content, stop_reason):
        self.content = content
        self.stop_reason = stop_reason


SAMPLE_FINDING = {
    "file": "app/tools.py",
    "line_start": 10,
    "line_end": 10,
    "severity": Severity.WARNING.value,
    "category": Category.STYLE.value,
    "message": "unused import",
}


@pytest.fixture
def stub_execute(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def fake_execute(name, args, *, repo_path):
        calls.append((name, args))
        return f"result-of-{name}"

    monkeypatch.setattr("app.agent.execute", fake_execute)
    return calls


@pytest.mark.asyncio
async def test_run_ruff_then_submit(stub_execute, tmp_path):
    llm = AsyncMock()
    llm.create_message.side_effect = [
        Resp(
            content=[
                Block(
                    "tool_use",
                    id="t1",
                    name="run_ruff",
                    input={"path": "app/tools.py"},
                )
            ],
            stop_reason="tool_use",
        ),
        Resp(
            content=[
                Block(
                    "tool_use",
                    id="t2",
                    name="submit_review",
                    input={
                        "summary": "한 가지 문제 발견.",
                        "findings": [SAMPLE_FINDING],
                    },
                )
            ],
            stop_reason="tool_use",
        ),
    ]

    result = await run_review(
        "diff --git a/app/tools.py b/app/tools.py\n+++ b/app/tools.py",
        repo_path=str(tmp_path),
        llm=llm,
    )

    assert result.summary == "한 가지 문제 발견."
    assert len(result.findings) == 1
    assert result.findings[0].file == "app/tools.py"
    assert result.findings[0].severity == Severity.WARNING
    assert len(result.trace) == 2
    assert stub_execute == [("run_ruff", {"path": "app/tools.py"})]


@pytest.mark.asyncio
async def test_submit_review_short_circuits(stub_execute, tmp_path):
    llm = AsyncMock()
    llm.create_message.side_effect = [
        Resp(
            content=[
                Block(
                    "tool_use",
                    id="t1",
                    name="submit_review",
                    input={"summary": "clean", "findings": []},
                )
            ],
            stop_reason="tool_use",
        ),
        Resp(content=[Block("text", text="should not reach")], stop_reason="end_turn"),
    ]

    result = await run_review("diff", repo_path=str(tmp_path), llm=llm)

    assert result.summary == "clean"
    assert result.findings == []
    assert llm.create_message.call_count == 1


@pytest.mark.asyncio
async def test_max_iter_forces_tool_choice(stub_execute, tmp_path):
    llm = AsyncMock()
    llm.create_message.side_effect = [
        Resp(
            content=[
                Block(
                    "tool_use",
                    id=f"t{i}",
                    name="run_ruff",
                    input={"path": "app"},
                )
            ],
            stop_reason="tool_use",
        )
        for i in range(2)
    ] + [
        Resp(
            content=[
                Block(
                    "tool_use",
                    id="final",
                    name="submit_review",
                    input={"summary": "forced", "findings": []},
                )
            ],
            stop_reason="tool_use",
        )
    ]

    await run_review("diff", repo_path=str(tmp_path), llm=llm, max_iter=3)

    first_kwargs = llm.create_message.call_args_list[0].kwargs
    last_kwargs = llm.create_message.call_args_list[-1].kwargs
    assert first_kwargs["tool_choice"] == {"type": "auto"}
    assert last_kwargs["tool_choice"] == {
        "type": "tool",
        "name": "submit_review",
    }


@pytest.mark.asyncio
async def test_max_iter_fallback_without_submit(stub_execute, tmp_path):
    llm = AsyncMock()
    llm.create_message.side_effect = [
        Resp(
            content=[Block("text", text=f"말만 하는 모델 {i}")],
            stop_reason="end_turn",
        )
        for i in range(3)
    ]

    result = await run_review("diff", repo_path=str(tmp_path), llm=llm, max_iter=3)

    assert result.summary == "(제출 누락)"
    assert result.findings == []
    assert len(result.trace) == 3


@pytest.mark.asyncio
async def test_tool_result_sent_back(stub_execute, tmp_path):
    llm = AsyncMock()
    llm.create_message.side_effect = [
        Resp(
            content=[
                Block(
                    "tool_use",
                    id="t1",
                    name="read_file",
                    input={"path": "app/tools.py", "start": 1, "end": 5},
                )
            ],
            stop_reason="tool_use",
        ),
        Resp(
            content=[
                Block(
                    "tool_use",
                    id="t2",
                    name="submit_review",
                    input={"summary": "done", "findings": []},
                )
            ],
            stop_reason="tool_use",
        ),
    ]

    await run_review("diff", repo_path=str(tmp_path), llm=llm)

    second_messages = llm.create_message.call_args_list[1].kwargs["messages"]
    assert any(
        isinstance(m["content"], list)
        and any(c.get("type") == "tool_result" for c in m["content"])
        for m in second_messages
    )
