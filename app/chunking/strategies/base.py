from abc import ABC, abstractmethod
from app.models.chunk import ParsedBlock, Chunk


class BaseSplitter(ABC):
    @abstractmethod
    def split(self, blocks: list[ParsedBlock], **kwargs) -> list[dict]:
        """Split parsed blocks into chunks. Returns list of chunk dicts."""
        pass
