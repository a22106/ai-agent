from typing import Protocol, Any
from anthropic import AsyncAnthropic


class LLMClient(Protocol):
    async def create_message(
        self,
        messages: list,
        tools: list,
        system: str,
        tool_choice: dict | None = None,
    ) -> Any: ...


class AnthropicClient:
    def __init__(self, api_key: str, model: str = "claude-sonnet-4-5"):
        self.client = AsyncAnthropic(api_key=api_key)
        self.model = model

    async def create_message(
        self,
        messages: list,
        tools: list,
        system: str,
        tool_choice: dict | None = None,
    ):
        kwargs: dict = {
            "model": self.model,
            "max_tokens": 4096,
            "system": system,
            "tools": tools,
            "messages": messages,
        }
        if tool_choice is not None:
            kwargs["tool_choice"] = tool_choice
        return await self.client.messages.create(**kwargs)
