import logging
from app.models.response import RecallResult, AssembledContext, SourceRef

logger = logging.getLogger(__name__)


class ContextAssembler:
    async def assemble(
        self,
        results: list[RecallResult],
        max_tokens: int = 12000,
    ) -> AssembledContext:
        contexts = []
        used_tokens = 0
        seen_sources = set()

        # Collect unique doc_ids to batch-fetch titles
        doc_ids = list({r.doc_id for r in results if r.doc_id})
        doc_titles = {}
        if doc_ids:
            try:
                from app.storage.postgres_store import pg_store
                for doc_id in doc_ids:
                    doc_info = await pg_store.get_document(doc_id)
                    if doc_info:
                        doc_titles[doc_id] = doc_info.get("title", "") or ""
            except Exception as e:
                logger.warning(f"Failed to fetch document titles: {e}")

        for result in results:
            tokens = len(result.text) // 2  # Rough estimate
            if used_tokens + tokens > max_tokens:
                break

            # Attach doc_title to the result for prompt formatting
            if result.doc_id and result.doc_id in doc_titles:
                result.doc_title = doc_titles[result.doc_id]

            contexts.append(result)
            used_tokens += tokens

            # Track unique sources
            source_key = f"{result.doc_id}:{result.page_range}"
            if source_key not in seen_sources:
                seen_sources.add(source_key)

        # Build source references
        sources = []
        seen = set()
        for r in contexts:
            key = f"{r.doc_id}:{r.page_range}"
            if key not in seen:
                sources.append(SourceRef(
                    doc_id=r.doc_id,
                    doc_title=getattr(r, "doc_title", ""),
                    page_range=r.page_range,
                    heading=r.heading_hierarchy,
                    score=r.score,
                ))
                seen.add(key)

        return AssembledContext(
            contexts=contexts,
            sources=sources,
            total_tokens=used_tokens,
        )


context_assembler = ContextAssembler()
