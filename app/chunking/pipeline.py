from app.models.chunk import ParsedBlock
from app.chunking.strategies.fixed_token import fixed_token_splitter
from app.chunking.strategies.paragraph import paragraph_splitter


STRATEGY_MAP = {
    "fixed_token": fixed_token_splitter,
    "paragraph": paragraph_splitter,
    # TODO: "parent_child": parent_child_splitter,
    # TODO: "page_index": page_index_splitter,
}


class ChunkingPipeline:
    def chunk(
        self,
        blocks: list[ParsedBlock],
        strategy: str = "fixed_token",
        **kwargs,
    ) -> list[dict]:
        splitter = STRATEGY_MAP.get(strategy)
        if not splitter:
            raise ValueError(f"Unknown chunking strategy: {strategy}")

        return splitter.split(blocks, **kwargs)


chunking_pipeline = ChunkingPipeline()
