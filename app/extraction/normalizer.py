from app.models.chunk import ParsedBlock


class Normalizer:
    """Convert parser outputs to unified ParsedBlock format."""

    def normalize(
        self,
        doc_id: str,
        blocks: list[dict],
        parse_method: str = "standard",
    ) -> list[ParsedBlock]:
        result = []
        for block in blocks:
            result.append(ParsedBlock(
                doc_id=doc_id,
                block_type=block.get("type", "text"),
                content=block.get("content", ""),
                page=block.get("page"),
                position=block.get("position"),
                images=block.get("images", []),
                table_data=block.get("table_data"),
                parse_method=parse_method,
                metadata=block.get("metadata", {}),
            ))
        return result


normalizer = Normalizer()
