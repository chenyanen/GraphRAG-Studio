import openpyxl


class ExcelParser:
    def parse(self, file_path: str) -> list[dict]:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        blocks = []

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                if any(cells):  # Skip empty rows
                    rows.append(cells)

            if not rows:
                continue

            # Convert to markdown table
            md_lines = []
            for i, row in enumerate(rows):
                md_lines.append("| " + " | ".join(row) + " |")
                if i == 0:
                    md_lines.append("| " + " | ".join(["---"] * len(row)) + " |")

            blocks.append({
                "type": "table",
                "content": f"## Sheet: {sheet_name}\n\n" + "\n".join(md_lines),
                "table_data": rows,
                "metadata": {"sheet_name": sheet_name},
            })

        wb.close()
        return blocks


excel_parser = ExcelParser()
