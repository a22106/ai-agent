from enum import Enum
from pydantic import BaseModel, Field, model_validator


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class Category(str, Enum):
    BUG = "bug"
    STYLE = "style"
    PERF = "perf"
    SECURITY = "security"


class ReviewRequest(BaseModel):
    diff: str = Field(min_length=1, description="Unified diff text.")
    repo_path: str = Field(
        min_length=1,
        description="Absolute path to the checked-out repository on the server.",
    )


class Finding(BaseModel):
    file: str = Field(min_length=1)
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    severity: Severity
    category: Category
    message: str = Field(min_length=1)
    suggestion: str | None = None

    @model_validator(mode="after")
    def _line_range(self) -> "Finding":
        if self.line_end < self.line_start:
            raise ValueError("line_end must be >= line_start")
        return self


class ReviewResult(BaseModel):
    summary: str
    findings: list[Finding]
    trace: list[dict]
