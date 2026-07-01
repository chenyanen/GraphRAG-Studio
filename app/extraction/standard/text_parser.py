class TextParser:
    def parse(self, file_path: str) -> list[dict]:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        if not content.strip():
            return []

        # Split by double newlines to get paragraphs
        paragraphs = content.split("\n\n")
        blocks = []
        for para in paragraphs:
            text = para.strip()
            if text:
                blocks.append({"type": "text", "content": text})

        return blocks


text_parser = TextParser()
