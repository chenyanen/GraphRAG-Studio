from pathlib import Path
from docx import Document as DocxDocument


class DocxParser:
    def parse(self, file_path: str) -> list[dict]:
        doc = DocxDocument(file_path)
        blocks = []

        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue

            # Check heading style
            style = para.style.name if para.style else ""
            block_type = "text"
            level = 0
            if style.startswith("Heading"):
                block_type = "title"
                try:
                    level = int(style.replace("Heading ", ""))
                except ValueError:
                    level = 1

            block = {"type": block_type, "content": text, "metadata": {}}
            if level > 0:
                block["metadata"]["heading_level"] = level
            blocks.append(block)

        for table in doc.tables:
            rows = []
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                rows.append(cells)
            if rows:
                # Convert to markdown table
                md_lines = []
                for i, row in enumerate(rows):
                    md_lines.append("| " + " | ".join(row) + " |")
                    if i == 0:
                        md_lines.append("| " + " | ".join(["---"] * len(row)) + " |")
                blocks.append({
                    "type": "table",
                    "content": "\n".join(md_lines),
                    "table_data": rows,
                })

        return blocks


docx_parser = DocxParser()
