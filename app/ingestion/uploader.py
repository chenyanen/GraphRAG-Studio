from uuid import UUID
from pathlib import Path
from app.models.document import DocumentCreate, ParseMethod
from app.storage.postgres_store import pg_store
from app.storage.file_store import file_store


ALLOWED_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".md", ".txt", ".html",
    ".xlsx", ".xls", ".csv", ".ppt", ".pptx",
    ".jpg", ".jpeg", ".png", ".tiff",
}


class Uploader:
    async def upload(
        self,
        file_name: str,
        content: bytes,
        parse_method: ParseMethod = ParseMethod.STANDARD,
        tenant_id: UUID | None = None,
        kb_id: UUID | None = None,
    ) -> UUID:
        # Validate extension
        ext = Path(file_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError(f"Unsupported file type: {ext}")

        # Save file
        file_path, content_hash, saved_name = file_store.save_upload(file_name, content)

        # Create document record
        doc = DocumentCreate(
            title=Path(file_name).stem,
            file_name=file_name,
            file_type=ext.lstrip("."),
            file_size=len(content),
            file_path=file_path,
            parse_method=parse_method,
        )
        doc_id = await pg_store.create_document(doc, tenant_id=tenant_id, kb_id=kb_id)

        return doc_id


uploader = Uploader()
