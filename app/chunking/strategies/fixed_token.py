import tiktoken
from app.models.chunk import ParsedBlock
from app.chunking.strategies.base import BaseSplitter


def count_tokens(text: str, encoding_name: str = "cl100k_base") -> int:
    enc = tiktoken.get_encoding(encoding_name)
    return len(enc.encode(text))


def split_text_by_tokens(
    text: str,
    chunk_size: int,
    overlap: int,
    encoding_name: str = "cl100k_base",
) -> list[str]:
    enc = tiktoken.get_encoding(encoding_name)
    tokens = enc.encode(text)

    if len(tokens) <= chunk_size:
        return [text]

    chunks = []
    start = 0
    while start < len(tokens):
        end = min(start + chunk_size, len(tokens))
        chunk_tokens = tokens[start:end]
        chunks.append(enc.decode(chunk_tokens))
        if end >= len(tokens):
            break
        start += chunk_size - overlap

    return chunks


class FixedTokenSplitter(BaseSplitter):
    def split(
        self,
        blocks: list[ParsedBlock],
        chunk_size: int = 512,
        overlap: int = 64,
        **kwargs,
    ) -> list[dict]:
        # Merge all block content
        full_text = "\n\n".join(b.content for b in blocks if b.content.strip())
        if not full_text.strip():
            return []

        # Collect metadata
        pages = set()
        block_types = set()
        for b in blocks:
            if b.page is not None:
                pages.add(b.page)
            block_types.add(b.block_type)

        # Split by tokens
        text_chunks = split_text_by_tokens(full_text, chunk_size, overlap)

        result = []
        for i, text in enumerate(text_chunks):
            result.append({
                "text": text,
                "chunk_index": i,
                "token_count": count_tokens(text),
                "split_strategy": "fixed_token",
                "heading_hierarchy": [],
                "page_range": sorted(pages) if pages else [],
                "block_types": list(block_types),
                "metadata": {},
            })

        return result


fixed_token_splitter = FixedTokenSplitter()
