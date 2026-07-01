"""Paragraph-based chunking strategy.

Splits text by paragraphs (double newlines), then merges small paragraphs
together until they reach the target chunk size. Preserves paragraph boundaries.
"""
from app.models.chunk import ParsedBlock
from app.chunking.strategies.base import BaseSplitter
from app.chunking.strategies.fixed_token import count_tokens


class ParagraphSplitter(BaseSplitter):
    def split(
        self,
        blocks: list[ParsedBlock],
        chunk_size: int = 512,
        min_chunk_size: int = 100,
        **kwargs,
    ) -> list[dict]:
        # Group blocks by page
        pages: dict[int, list[ParsedBlock]] = {}
        for b in blocks:
            page = b.page or 0
            pages.setdefault(page, []).append(b)

        result = []
        chunk_index = 0

        for page_num in sorted(pages.keys()):
            page_blocks = pages[page_num]
            paragraphs = self._extract_paragraphs(page_blocks)

            # Merge small paragraphs into chunks
            current_text = ""
            current_headings = []
            current_block_types = set()

            for para in paragraphs:
                para_tokens = count_tokens(para["text"])

                # If single paragraph exceeds chunk_size, split it
                if para_tokens > chunk_size:
                    # Flush current buffer
                    if current_text.strip():
                        result.append(self._make_chunk(
                            current_text, chunk_index, page_num,
                            list(current_headings), list(current_block_types),
                        ))
                        chunk_index += 1
                        current_text = ""
                        current_headings = []
                        current_block_types = set()

                    # Split large paragraph by sentences
                    sub_chunks = self._split_large_paragraph(
                        para["text"], chunk_size
                    )
                    for sc in sub_chunks:
                        result.append(self._make_chunk(
                            sc, chunk_index, page_num,
                            para.get("headings", []),
                            [para.get("block_type", "text")],
                        ))
                        chunk_index += 1
                    continue

                # Check if adding this paragraph would exceed chunk_size
                combined = current_text + "\n\n" + para["text"] if current_text else para["text"]
                if count_tokens(combined) > chunk_size and current_text.strip():
                    # Flush current buffer
                    result.append(self._make_chunk(
                        current_text, chunk_index, page_num,
                        list(current_headings), list(current_block_types),
                    ))
                    chunk_index += 1
                    current_text = para["text"]
                    current_headings = para.get("headings", []).copy()
                    current_block_types = {para.get("block_type", "text")}
                else:
                    current_text = combined
                    if para.get("headings"):
                        current_headings = para["headings"]
                    current_block_types.add(para.get("block_type", "text"))

            # Flush remaining
            if current_text.strip() and count_tokens(current_text) >= min_chunk_size:
                result.append(self._make_chunk(
                    current_text, chunk_index, page_num,
                    list(current_headings), list(current_block_types),
                ))
                chunk_index += 1
            elif current_text.strip():
                # Merge very small chunk with previous if possible
                if result:
                    prev = result[-1]
                    prev["text"] += "\n\n" + current_text
                    prev["token_count"] = count_tokens(prev["text"])
                else:
                    result.append(self._make_chunk(
                        current_text, chunk_index, page_num,
                        list(current_headings), list(current_block_types),
                    ))
                    chunk_index += 1

        return result

    def _extract_paragraphs(self, blocks: list[ParsedBlock]) -> list[dict]:
        """Extract paragraphs from blocks, preserving heading context."""
        paragraphs = []
        current_headings = []

        for block in blocks:
            if block.block_type == "title":
                current_headings = [block.content.strip()]
                continue

            # Split content by double newlines to get paragraphs
            parts = block.content.split("\n\n")
            for part in parts:
                text = part.strip()
                if text:
                    paragraphs.append({
                        "text": text,
                        "headings": current_headings.copy(),
                        "block_type": block.block_type,
                    })

        return paragraphs

    def _split_large_paragraph(self, text: str, chunk_size: int) -> list[str]:
        """Split a large paragraph by sentences."""
        # Chinese and English sentence delimiters
        sentences = []
        current = ""
        for char in text:
            current += char
            if char in "。！？.!?\n":
                if current.strip():
                    sentences.append(current.strip())
                current = ""
        if current.strip():
            sentences.append(current.strip())

        # Merge sentences into chunks
        chunks = []
        current_chunk = ""
        for sent in sentences:
            combined = current_chunk + sent if current_chunk else sent
            if count_tokens(combined) > chunk_size and current_chunk:
                chunks.append(current_chunk)
                current_chunk = sent
            else:
                current_chunk = combined

        if current_chunk.strip():
            chunks.append(current_chunk)

        return chunks if chunks else [text]

    def _make_chunk(
        self,
        text: str,
        chunk_index: int,
        page: int,
        headings: list[str],
        block_types: list[str],
    ) -> dict:
        return {
            "text": text,
            "chunk_index": chunk_index,
            "token_count": count_tokens(text),
            "split_strategy": "paragraph",
            "heading_hierarchy": headings,
            "page_range": [page] if page else [],
            "block_types": block_types or ["text"],
            "metadata": {},
        }


paragraph_splitter = ParagraphSplitter()
