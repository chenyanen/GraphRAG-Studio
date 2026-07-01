import hashlib
import shutil
from pathlib import Path
from uuid import uuid4
from app.config import settings


class FileStore:
    def save_upload(self, file_name: str, content: bytes) -> tuple[str, str, str]:
        """Save uploaded file. Returns (file_path, content_hash, saved_name)."""
        content_hash = hashlib.sha256(content).hexdigest()
        ext = Path(file_name).suffix
        saved_name = f"{uuid4().hex}{ext}"
        file_path = settings.upload_dir / saved_name
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
        return str(file_path), content_hash, saved_name

    def read_file(self, file_path: str) -> bytes:
        return Path(file_path).read_bytes()

    def delete_file(self, file_path: str):
        p = Path(file_path)
        if p.exists():
            p.unlink()

    def save_image(self, doc_id: str, image_data: bytes, ext: str = ".png") -> str:
        """Save image file. Returns image path."""
        image_name = f"{uuid4().hex}{ext}"
        image_path = settings.images_dir / doc_id / image_name
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(image_data)
        return str(image_path)


file_store = FileStore()
