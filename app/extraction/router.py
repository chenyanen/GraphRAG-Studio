from pathlib import Path
from app.models.document import ParseMethod
from app.models.chunk import ParsedBlock
from app.config import settings
from app.extraction.normalizer import normalizer
from app.extraction.standard.docx_parser import docx_parser
from app.extraction.standard.markdown_parser import markdown_parser
from app.extraction.standard.text_parser import text_parser
from app.extraction.standard.excel_parser import excel_parser
from app.extraction.standard.pdf_parser import pdf_parser

# Precision parsers (MinerU)
try:
    from app.extraction.precision.mineru_parser import mineru_parser
    HAS_MINERU = True
except ImportError:
    HAS_MINERU = False


PARSER_MAP = {
    "pdf": pdf_parser,
    "docx": docx_parser,
    "doc": docx_parser,
    "md": markdown_parser,
    "markdown": markdown_parser,
    "txt": text_parser,
    "xlsx": excel_parser,
    "xls": excel_parser,
    "csv": text_parser,  # TODO: dedicated CSV parser
    "html": text_parser,  # TODO: dedicated HTML parser
}

PRECISION_PARSER_MAP = {
    "pdf": mineru_parser if HAS_MINERU else None,
}


class ExtractionRouter:
    def extract(
        self,
        doc_id: str,
        file_path: str,
        file_type: str,
        parse_method: ParseMethod = ParseMethod.STANDARD,
    ) -> list[ParsedBlock]:
        file_type = file_type.lower().lstrip(".")

        if parse_method == ParseMethod.STANDARD:
            return self._standard_extract(doc_id, file_path, file_type)
        elif parse_method == ParseMethod.PRECISION:
            return self._precision_extract(doc_id, file_path, file_type)
        elif parse_method == ParseMethod.MULTIMODAL:
            # TODO: Multimodal LLM extraction
            return self._standard_extract(doc_id, file_path, file_type)

        raise ValueError(f"Unknown parse method: {parse_method}")

    def _standard_extract(self, doc_id: str, file_path: str, file_type: str) -> list[ParsedBlock]:
        parser = PARSER_MAP.get(file_type)
        if not parser:
            raise ValueError(f"Unsupported file type for standard parsing: {file_type}")

        raw_blocks = parser.parse(file_path)
        return normalizer.normalize(doc_id, raw_blocks, parse_method="standard")

    def _precision_extract(self, doc_id: str, file_path: str, file_type: str) -> list[ParsedBlock]:
        if not HAS_MINERU:
            raise ValueError("MinerU is not installed. Use standard parsing or install MinerU.")

        if not settings.mineru_enabled:
            raise ValueError("MinerU is disabled in config. Set MINERU_ENABLED=true")

        parser = PRECISION_PARSER_MAP.get(file_type)
        if not parser:
            raise ValueError(f"MinerU does not support file type: {file_type}")

        raw_blocks = parser.parse(file_path)
        return normalizer.normalize(doc_id, raw_blocks, parse_method="precision")


extraction_router = ExtractionRouter()
