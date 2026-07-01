"""PDF parser using PyMuPDF (fitz)."""
import fitz  # PyMuPDF


class PDFParser:
    def parse(self, file_path: str) -> list[dict]:
        doc = fitz.open(file_path)
        blocks = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            # Extract text blocks
            text_blocks = page.get_text("blocks")

            for block in text_blocks:
                # block format: (x0, y0, x1, y1, text, block_no, block_type)
                if len(block) < 5:
                    continue

                text = block[4].strip()
                if not text:
                    continue

                # Check if it's a heading (heuristic: short text, bold, or large font)
                block_type = "text"
                metadata = {"page": page_num + 1}

                # Try to detect headings by checking font info
                try:
                    # Get detailed text info
                    text_dict = page.get_text("dict")
                    for tb in text_dict.get("blocks", []):
                        if tb.get("type") == 0:  # Text block
                            for line in tb.get("lines", []):
                                for span in line.get("spans", []):
                                    if text in span.get("text", ""):
                                        font_size = span.get("size", 12)
                                        font_name = span.get("font", "")
                                        if font_size > 14 or "Bold" in font_name:
                                            block_type = "title"
                                            metadata["heading_level"] = 1 if font_size > 18 else 2
                                            break
                except Exception:
                    pass

                # Check for common heading patterns
                lines = text.split("\n")
                for line in lines:
                    line = line.strip()
                    if line and len(line) < 100 and not line.endswith("。"):
                        # Might be a heading
                        if any(line.startswith(prefix) for prefix in ["第", "章", "节", "一、", "二、", "三、", "1.", "2.", "3."]):
                            block_type = "title"
                            break

                blocks.append({
                    "type": block_type,
                    "content": text,
                    "metadata": metadata,
                })

        doc.close()
        return blocks


pdf_parser = PDFParser()
