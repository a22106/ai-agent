from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.main import app, get_llm
from tests.test_agent import Block, Resp


def fake_llm():
    llm = AsyncMock()
    llm.create_message.return_value = Resp(
        content=[
            Block(
                "tool_use",
                id="t1",
                name="submit_review",
                input={
                    "summary": "clean",
                    "findings": [],
                },
            )
        ],
        stop_reason="tool_use",
    )
    return llm


app.dependency_overrides[get_llm] = fake_llm
client = TestClient(app)


def test_review_endpoint(tmp_path):
    r = client.post(
        "/api/v1/reviews",
        json={
            "diff": "diff --git a/x b/x\n+++ b/x\n@@ -0,0 +1 @@\n+hello\n",
            "repo_path": str(tmp_path),
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["summary"] == "clean"
    assert body["findings"] == []
    assert isinstance(body["trace"], list)


def test_review_rejects_empty_diff(tmp_path):
    r = client.post(
        "/api/v1/reviews",
        json={"diff": "", "repo_path": str(tmp_path)},
    )
    assert r.status_code == 422


def test_openapi_has_summary_and_description():
    r = client.get("/openapi.json")
    assert r.status_code == 200
    spec = r.json()["paths"]["/api/v1/reviews"]["post"]
    assert spec["summary"] == "Review a unified diff"
    assert spec.get("description")
