import shutil

import pytest

from app.tools import (
    MAX_SEARCH_HITS,
    ToolError,
    _safe_path,
    execute,
)


@pytest.fixture
def fake_repo(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "tools.py").write_text(
        "import os\n\n\ndef greet():\n    return 'hi'\n", encoding="utf-8"
    )
    (tmp_path / "app" / "main.py").write_text(
        "from .tools import greet\n\n\nprint(greet())\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text("# repo\n", encoding="utf-8")
    return tmp_path


def test_safe_path_accepts_relative(fake_repo):
    resolved = _safe_path(str(fake_repo), "app/tools.py")
    assert resolved == fake_repo / "app" / "tools.py"


def test_safe_path_accepts_dot_prefix(fake_repo):
    assert _safe_path(str(fake_repo), "./app/tools.py") == fake_repo / "app" / "tools.py"


def test_safe_path_rejects_escape(fake_repo):
    with pytest.raises(ToolError, match="escapes"):
        _safe_path(str(fake_repo), "../etc/passwd")


def test_safe_path_rejects_nonexistent_repo(tmp_path):
    with pytest.raises(ToolError, match="not a directory"):
        _safe_path(str(tmp_path / "nope"), "anything")


@pytest.mark.asyncio
async def test_read_file_full(fake_repo):
    out = await execute("read_file", {"path": "app/tools.py"}, repo_path=str(fake_repo))
    assert "1: import os" in out
    assert "4: def greet():" in out


@pytest.mark.asyncio
async def test_read_file_range(fake_repo):
    out = await execute(
        "read_file",
        {"path": "app/tools.py", "start": 4, "end": 5},
        repo_path=str(fake_repo),
    )
    assert "4: def greet():" in out
    assert "1: import os" not in out


@pytest.mark.asyncio
async def test_read_file_missing(fake_repo):
    out = await execute(
        "read_file", {"path": "app/nope.py"}, repo_path=str(fake_repo)
    )
    assert out.startswith("error: ")


@pytest.mark.asyncio
async def test_read_file_escape(fake_repo):
    out = await execute(
        "read_file", {"path": "../../etc/passwd"}, repo_path=str(fake_repo)
    )
    assert "escapes repo" in out


@pytest.mark.asyncio
async def test_search_code_match(fake_repo):
    out = await execute(
        "search_code", {"pattern": r"def greet"}, repo_path=str(fake_repo)
    )
    assert "app/tools.py:4" in out


@pytest.mark.asyncio
async def test_search_code_no_match(fake_repo):
    out = await execute(
        "search_code", {"pattern": r"nonexistent_symbol_xyz"}, repo_path=str(fake_repo)
    )
    assert out == ""


@pytest.mark.asyncio
async def test_search_code_path_glob_filter(fake_repo):
    out = await execute(
        "search_code",
        {"pattern": r"greet", "path_glob": "app/*.py"},
        repo_path=str(fake_repo),
    )
    assert "app/tools.py" in out
    assert "app/main.py" in out
    assert "README.md" not in out


@pytest.mark.asyncio
async def test_search_code_rejects_parent_glob(fake_repo):
    out = await execute(
        "search_code",
        {"pattern": r"greet", "path_glob": "../*.py"},
        repo_path=str(fake_repo),
    )
    assert "not allowed" in out


@pytest.mark.asyncio
async def test_search_code_caps_hits(fake_repo):
    big = fake_repo / "big.py"
    big.write_text("\n".join("x = 1" for _ in range(MAX_SEARCH_HITS + 20)))
    out = await execute(
        "search_code", {"pattern": r"x = 1"}, repo_path=str(fake_repo)
    )
    assert len(out.splitlines()) == MAX_SEARCH_HITS


@pytest.mark.asyncio
async def test_unknown_tool(fake_repo):
    out = await execute("nope", {}, repo_path=str(fake_repo))
    assert "unknown tool" in out


@pytest.mark.skipif(shutil.which("ruff") is None and shutil.which("uv") is None,
                    reason="ruff not available")
@pytest.mark.asyncio
async def test_run_ruff_finds_unused_import(fake_repo):
    out = await execute(
        "run_ruff", {"path": "app/tools.py"}, repo_path=str(fake_repo)
    )
    assert "F401" in out or "unused" in out.lower()
