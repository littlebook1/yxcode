from abc import ABC, abstractmethod
from collections.abc import AsyncIterator


class BaseProvider(ABC):
    def __init__(self, config: dict):
        self.model_id: str = config["model_id"]
        self.api_key: str = config["api_key"]
        self.base_url: str = config["base_url"]
        self.max_tokens: int = config.get("max_tokens", 4096)
        self.temperature: float = config.get("temperature", 0.1)
        self.config = config

    @abstractmethod
    async def stream(self, messages: list[dict], **kwargs) -> AsyncIterator[str]:
        # async generator: subclasses must use `yield`
        raise NotImplementedError
        yield  # make this an async generator in the abstract sense

    @abstractmethod
    async def complete(self, messages: list[dict], **kwargs) -> str:
        ...

    async def complete_with_tools(self, messages: list[dict], tools: list[dict], **kwargs) -> dict:
        raise NotImplementedError(f"{self.__class__.__name__} does not support tool calls")
