"""Community summary generation using LLM.

Generates titles and summaries for detected communities,
embeds summaries, and stores them in Qdrant.
"""
import asyncio
import json
import logging
from app.llm.client import llm_client
from app.llm.embedder import embedder
from app.storage.qdrant_store import qdrant_store
from app.config import settings

logger = logging.getLogger(__name__)

SUMMARY_PROMPT = """你是一个知识图谱分析专家。以下是从文档知识库中提取的实体集合，算法将它们聚类为一个知识社区。

## 社区实体
{entities}

## 实体间关系
{relations}

## 任务
为该知识社区生成一个概括性的标题和摘要。摘要应：
1. 概括这群实体共同描述的知识主题
2. 解释核心实体之间的关系模式
3. 控制在 200 字以内

## 输出格式
严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "title": "社区标题（15字以内）",
  "summary": "社区摘要（200字以内）"
}}"""


class CommunitySummarizer:
    """Generate summaries for communities and store embeddings."""

    async def summarize_communities(
        self,
        communities: list[dict],
        kuzu_store,
    ) -> list[dict]:
        """Generate summaries for communities and store in Qdrant.

        Only summarizes level-0 communities. Parent communities
        aggregate child summaries.

        Previous community embeddings are cleared before storing new ones,
        since community detection runs on the full graph each time.
        """
        try:
            qdrant_store.client.delete_collection("rag_communities")
        except Exception:
            pass
        qdrant_store.ensure_collection("rag_communities")

        level0_comms = [c for c in communities if c["level"] == 0]

        # Get entity details and relations for each community
        summarized = []
        for comm in level0_comms:
            try:
                entity_names = comm.get("entity_names", [])
                if not entity_names:
                    continue

                # Build entity list string
                entity_lines = []
                for name in entity_names[:20]:  # Limit to prevent context overflow
                    entity_lines.append(f"- {name}")
                entities_str = "\n".join(entity_lines)

                # Build relation string (simplified since we don't have per-community relations easily)
                relations_str = "（关系已嵌入知识图谱结构）"

                prompt = SUMMARY_PROMPT.format(entities=entities_str, relations=relations_str)
                messages = [{"role": "user", "content": prompt}]
                response = await llm_client.generate(messages, max_tokens=300)

                response = response.strip()
                if response.startswith("```"):
                    response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                    response = response.rsplit("```", 1)[0]

                data = json.loads(response)
                comm["title"] = data.get("title", f"社区 {comm['id']}")
                comm["summary"] = data.get("summary", "")
                comm["generated"] = True
                summarized.append(comm)

                # Store summary embedding in Qdrant
                try:
                    vector = embedder.encode([comm["summary"]])[0]
                    from uuid import uuid4
                    import numpy as np
                    # Normalize (embedder might already do this, but be safe)
                    norm = np.linalg.norm(vector)
                    if norm > 0:
                        vector = (vector / norm).tolist()

                    from qdrant_client.models import PointStruct
                    qdrant_store.client.upsert(
                        collection_name="rag_communities",
                        points=[PointStruct(
                            id=str(uuid4()),
                            vector={"content": vector},
                            payload={
                                "community_id": comm["id"],
                                "level": comm["level"],
                                "title": comm["title"],
                                "summary": comm["summary"],
                                "entity_names": comm.get("entity_names", []),
                            },
                        )],
                    )
                except Exception as e:
                    logger.warning(f"Failed to embed community {comm['id']}: {e}")

            except Exception as e:
                logger.warning(f"Community summarization failed for {comm.get('id')}: {e}")

        logger.info(f"CommunitySummarizer: summarized {len(summarized)} communities")
        return summarized


community_summarizer = CommunitySummarizer()
