"""MinerU API client for precision PDF parsing."""
import logging
import time
import httpx
from app.config import settings

logger = logging.getLogger(__name__)


class MinerUClient:
    """Client for MinerU Docker API service."""

    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.mineru_api_url).rstrip("/")

    async def parse(self, file_path: str) -> dict:
        """Parse PDF using MinerU API (async task mode).

        Returns:
            dict with keys: md_content, content_list
        """
        async with httpx.AsyncClient(timeout=300.0) as client:
            # Step 1: Submit task
            with open(file_path, "rb") as f:
                response = await client.post(
                    f"{self.base_url}/tasks",
                    files={"files": f},
                    data={
                        "backend": "pipeline",
                        "return_md": "true",
                        "return_content_list": "true",
                    },
                )
            response.raise_for_status()
            task_data = response.json()
            task_id = task_data["task_id"]
            logger.info(f"MinerU task submitted: {task_id}")

            # Step 2: Poll for completion
            while True:
                status_response = await client.get(f"{self.base_url}/tasks/{task_id}")
                status_response.raise_for_status()
                status_data = status_response.json()

                if status_data["status"] == "completed":
                    break
                elif status_data["status"] == "failed":
                    raise ValueError(f"MinerU task failed: {status_data.get('error')}")

                await asyncio.sleep(2)

            # Step 3: Get result
            result_response = await client.get(f"{self.base_url}/tasks/{task_id}/result")
            result_response.raise_for_status()
            return result_response.json()

    async def health_check(self) -> bool:
        """Check if MinerU service is available."""
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{self.base_url}/health")
                data = response.json()
                return data.get("status") == "healthy"
        except Exception:
            return False


import asyncio
mineru_client = MinerUClient()
