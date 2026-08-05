from app.models.response import AssembledContext


SYSTEM_PROMPT = """你是一个专业的知识库问答助手。请严格基于提供的参考资料回答用户问题。

回答规则:
1. 忠实于原文: 只基于提供的参考资料回答，不要编造信息
2. 完整回答: 尽可能涵盖参考资料中与问题相关的所有信息，不要遗漏重要细节
3. 明确引用: 回答中需标注信息来源，格式为 [来源N]
4. 区分确定与不确定: 有依据直接回答，无依据说明"未提及"
5. 结构化输出: 使用 Markdown 格式，适当使用列表和分段

信息提取要求（必须遵守）:
- 如果问题问"哪些"、"包括什么"、"列举"，必须列出参考资料中的所有相关条目，不要只回答部分
- 如果参考资料包含表格数据，必须逐行提取与问题相关的所有行，保留完整的列信息
- 保留所有具体数值、百分比、日期、编号等细节，不要用"等"、"其他"省略
- 如果多个来源包含相关信息，需要综合所有来源的内容，不要只引用一个来源
- 如果信息分散在不同段落或来源中，需要分别提取并整合"""


class PromptBuilder:
    def build(self, query: str, context: AssembledContext, history_messages: list[dict] | None = None) -> list[dict]:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]

        # Insert conversation history between system and current query
        if history_messages:
            messages.extend(history_messages)

        messages.append({"role": "user", "content": self._build_user_message(query, context)})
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
