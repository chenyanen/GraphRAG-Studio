from app.models.response import AssembledContext


SYSTEM_PROMPT = """你是一个专业的知识库问答助手。请严格基于提供的参考资料回答用户问题。

回答规则:
1. 忠实于原文: 只基于提供的参考资料回答，不要编造信息
2. 明确引用: 回答中需标注信息来源，格式为 [来源N]
3. 区分确定与不确定: 有依据直接回答，无依据说明"未提及"
4. 结构化输出: 使用 Markdown 格式"""


class PromptBuilder:
    def build(self, query: str, context: AssembledContext) -> list[dict]:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": self._build_user_message(query, context)},
        ]
        return messages

    def _build_user_message(self, query: str, context: AssembledContext) -> str:
        parts = ["## 参考资料\n"]

        for i, ctx in enumerate(context.contexts, 1):
            source_info = self._format_source(ctx)
            parts.append(f"### [来源{i}] {source_info}\n")
            parts.append(ctx.text)
            parts.append("")

        parts.append(f"## 用户问题\n\n{query}")
        parts.append("\n## 输出要求\n\n- 使用 Markdown 格式\n- 在相关段落后标注 [来源N]")

        return "\n".join(parts)

    def _format_source(self, ctx) -> str:
        parts = []
        title = getattr(ctx, "doc_title", "")
        if title:
            parts.append(title)
        elif ctx.doc_id:
            parts.append(f"文档 {ctx.doc_id[:8]}")
        if ctx.page_range:
            parts.append(f"第{'-'.join(map(str, ctx.page_range))}页")
        if ctx.heading_hierarchy:
            parts.append(" > ".join(ctx.heading_hierarchy))
        return " | ".join(parts) if parts else "未知来源"


prompt_builder = PromptBuilder()
