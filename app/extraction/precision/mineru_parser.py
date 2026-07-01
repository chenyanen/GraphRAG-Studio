"""MinerU parser for precision PDF extraction using Docker API service."""
import logging
import re
import asyncio
from app.extraction.precision.mineru_client import mineru_client
from app.extraction.standard.pdf_parser import pdf_parser

logger = logging.getLogger(__name__)


class MinerUParser:
    """Parse PDF using MinerU Docker API with fallback to PyMuPDF."""

    def parse(self, file_path: str) -> list[dict]:
        """Parse PDF and return blocks in standard format."""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                # If already in an async context, use a new thread
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor() as pool:
                    result = pool.submit(asyncio.run, self._async_parse(file_path)).result()
            else:
                result = loop.run_until_complete(self._async_parse(file_path))
            return result
        except Exception as e:
            logger.error(f"MinerU parse failed: {e}, falling back to PyMuPDF")
            return pdf_parser.parse(file_path)

    async def _async_parse(self, file_path: str) -> list[dict]:
        """Async parse using MinerU API."""
        result = await mineru_client.parse(file_path)

        # Extract results
        results = result.get("results", {})
        if not results:
            raise ValueError("MinerU returned no results")

        # Get the first (and usually only) result
        file_result = list(results.values())[0]
        md_content = file_result.get("md_content", "")
        content_list = file_result.get("content_list", [])

        # Parse markdown content
        if md_content:
            return self._parse_markdown(md_content)

        # Fallback to content_list
        if content_list:
            return self._parse_content_list(content_list)

        raise ValueError("MinerU returned empty content")

    def _parse_markdown(self, markdown: str) -> list[dict]:
        """Parse MinerU markdown output to blocks."""
        blocks = []
        current_block = {"type": "text", "content": "", "metadata": {}}

        for line in markdown.split("\n"):
            # Heading detection
            heading_match = re.match(r'^(#{1,6})\s+(.+)$', line)
            if heading_match:
                if current_block["content"].strip():
                    blocks.append(current_block)
                level = len(heading_match.group(1))
                blocks.append({
                    "type": "title",
                    "content": heading_match.group(2).strip(),
                    "metadata": {"heading_level": level},
                })
                current_block = {"type": "text", "content": "", "metadata": {}}
                continue

            # Table detection (HTML tables from MinerU)
            if line.startswith("<table"):
                if current_block["content"].strip():
                    blocks.append(current_block)
                current_block = {"type": "table", "content": "", "metadata": {}}
                current_block["content"] += line + "\n"
                continue

            if line.startswith("</table>"):
                current_block["content"] += line + "\n"
                if current_block["content"].strip():
                    blocks.append(current_block)
                current_block = {"type": "text", "content": "", "metadata": {}}
                continue

            # Regular text
            if current_block["type"] == "table":
                current_block["content"] += line + "\n"
            else:
                current_block["content"] += line + "\n"

        if current_block["content"].strip():
            blocks.append(current_block)

        return blocks

    def _parse_content_list(self, content_list: list) -> list[dict]:
        """Parse MinerU content_list output to blocks."""
        blocks = []
        for item in content_list:
            item_type = item.get("type", "text")
            content = item.get("text", "")
            if not content.strip():
                continue

            block_type = "text"
            metadata = {}
            if item_type in ["title", "heading"]:
                block_type = "title"
                metadata["heading_level"] = item.get("level", 1)
            elif item_type == "table":
                block_type = "table"
            elif item_type == "image":
                block_type = "image"
                metadata["image_path"] = item.get("img_path", "")

            if "page_idx" in item:
                metadata["page"] = item["page_idx"] + 1

            blocks.append({
                "type": block_type,
                "content": content,
                "metadata": metadata,
            })

        return blocks


mineru_parser = MinerUParser()
