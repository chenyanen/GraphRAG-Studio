"""Context manager for multi-turn conversation with summary compression."""
import logging
from uuid import UUID
from app.storage.redis_store import redis_store
from app.storage.postgres_store import pg_store
from app.llm.client import llm_client

logger = logging.getLogger(__name__)

# Max recent message pairs to include (user + assistant = 1 pair)
MAX_RECENT_PAIRS = 3
# Trigger compression after this many message pairs
COMPRESS_THRESHOLD = 6

COMPRESS_PROMPT = """请将以下对话历史压缩为一段简洁的摘要，保留关键信息（讨论主题、重要结论、关键实体名称），
用于后续对话的上下文参考。不超过200字。

之前的摘要：{old_summary}

最近对话：
{formatted_messages}

输出纯文本摘要："""


class ContextManager:
    async def load_context(self, session_id: UUID) -> tuple[str, list[dict]]:
        """Load summary and recent messages for a session.

        Returns:
            (summary, recent_messages) where recent_messages are in OpenAI format
        """
        session_id_str = str(session_id)

        # 1. Try Redis for summary
        summary = await redis_store.get_session_summary(session_id_str)

        # 2. Fallback to DB
        if summary is None:
            session = await pg_store.get_session(session_id)
            if session:
                summary = session.get("summary", "") or ""
            else:
                summary = ""
            # Write back to Redis
            if summary:
                await redis_store.set_session_summary(session_id_str, summary)

        # 3. Load recent messages from DB
        all_messages = await pg_store.get_messages_by_session(session_id)

        # Take last N pairs (user+assistant)
        recent = all_messages[-(MAX_RECENT_PAIRS * 2):] if all_messages else []

        # Convert to OpenAI message format
        history_messages = []
        for msg in recent:
            role = msg["role"]
            if role in ("user", "assistant"):
                history_messages.append({
                    "role": role,
                    "content": msg["content"],
                })

        return summary, history_messages

    def build_history_messages(self, summary: str, recent_messages: list[dict]) -> list[dict]:
        """Build history messages for prompt injection.

        Returns a list of OpenAI-format messages to prepend before the current query.
        """
        messages = []

        # Add summary as a system context if present
        if summary:
            messages.append({
                "role": "user",
                "content": f"[对话历史摘要]\n{summary}",
            })
            messages.append({
                "role": "assistant",
                "content": "好的，我已了解之前的对话内容。请继续提问。",
            })

        # Add recent messages
        messages.extend(recent_messages)

        return messages

    def should_compress(self, message_count: int) -> bool:
        """Check if we should trigger summary compression."""
        return message_count >= COMPRESS_THRESHOLD * 2  # user + assistant pairs

    async def compress_history(self, session_id: UUID, old_summary: str, messages: list[dict]) -> str:
        """Compress conversation history into a summary using LLM.

        Args:
            session_id: The session to update
            old_summary: Previous summary (may be empty)
            messages: All messages to compress (OpenAI format)

        Returns:
            The new summary text
        """
        # Format messages for the compression prompt
        formatted = []
        for msg in messages:
            role_label = "用户" if msg["role"] == "user" else "助手"
            content = msg["content"][:300]  # Truncate long messages
            formatted.append(f"{role_label}: {content}")

        prompt = COMPRESS_PROMPT.format(
            old_summary=old_summary or "无",
            formatted_messages="\n".join(formatted),
        )

        try:
            new_summary = await llm_client.generate([
                {"role": "user", "content": prompt},
            ], max_tokens=512)
            new_summary = new_summary.strip()

            # Persist to DB
            await pg_store.update_session_summary(session_id, new_summary)

            # Persist to Redis
            await redis_store.set_session_summary(str(session_id), new_summary)

            logger.info(f"Compressed history for session {session_id}: {len(new_summary)} chars")
            return new_summary

        except Exception as e:
            logger.warning(f"History compression failed: {e}")
            return old_summary


context_manager = ContextManager()
