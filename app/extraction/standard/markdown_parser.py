import re


class MarkdownParser:
    def parse(self, file_path: str) -> list[dict]:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        blocks = []
        lines = content.split("\n")
        current_block = []
        current_type = "text"
        current_meta = {}

        for line in lines:
            # Check for heading
            heading_match = re.match(r"^(#{1,6})\s+(.+)$", line)
            if heading_match:
                # Flush current block
                if current_block:
                    blocks.append({
                        "type": current_type,
                        "content": "\n".join(current_block).strip(),
                        "metadata": current_meta,
                    })
                    current_block = []
                    current_meta = {}

                level = len(heading_match.group(1))
                blocks.append({
                    "type": "title",
                    "content": heading_match.group(2).strip(),
                    "metadata": {"heading_level": level},
                })
                current_type = "text"
                continue

            # Check for table
            if line.strip().startswith("|") and line.strip().endswith("|"):
                if current_type != "table":
                    if current_block:
                        blocks.append({
                            "type": current_type,
                            "content": "\n".join(current_block).strip(),
                            "metadata": current_meta,
                        })
                        current_block = []
                        current_meta = {}
                    current_type = "table"

            elif current_type == "table" and not line.strip().startswith("|"):
                # End of table
                if current_block:
                    table_content = "\n".join(current_block)
                    table_data = self._parse_table_rows(current_block)
                    blocks.append({
                        "type": "table",
                        "content": table_content,
                        "table_data": table_data,
                    })
                    current_block = []
                    current_meta = {}
                current_type = "text"

            current_block.append(line)

        # Flush remaining
        if current_block:
            text = "\n".join(current_block).strip()
            if text:
                if current_type == "table":
                    table_data = self._parse_table_rows(current_block)
                    blocks.append({"type": "table", "content": text, "table_data": table_data})
                else:
                    blocks.append({"type": current_type, "content": text, "metadata": current_meta})

        return blocks

    def _parse_table_rows(self, lines: list[str]) -> list[list[str]]:
        rows = []
        for line in lines:
            line = line.strip()
            if not line.startswith("|"):
                continue
            # Skip separator line
            if re.match(r"^\|[\s\-|]+\|$", line):
                continue
            cells = [c.strip() for c in line.split("|")[1:-1]]
            rows.append(cells)
        return rows


markdown_parser = MarkdownParser()
