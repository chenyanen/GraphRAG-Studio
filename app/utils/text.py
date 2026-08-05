"""Text processing utilities with jieba word segmentation.

Consistent with pg_jieba used in PostgreSQL BM25 search.
"""
import jieba

# Stop words — aligned with pg_jieba's built-in list (common particles, prepositions, punctuation)
STOP_WORDS = {
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一",
    "一个", "上", "也", "很", "到", "说", "要", "去", "你", "会", "着",
    "没有", "看", "好", "自己", "这", "他", "她", "它", "们", "那", "些",
    "什么", "怎么", "如何", "为什么", "可以", "可能", "应该", "需要",
    "把", "被", "让", "给", "对", "从", "向", "与", "或", "但", "而",
    "如果", "因为", "所以", "虽然", "但是", "然后", "进行", "通过",
    "根据", "按照", "关于", "对于", "由于", "以及", "及其",
    "中", "上", "下", "内", "外", "前", "后", "左", "右",
    "等", "等等", "例如", "如", "比", "及",
    "吗", "吧", "呢", "啊", "呀", "哦", "嗯",
    # Punctuation
    "，", "。", "、", "；", "：", "？", "！", "（", "）",
    "(", ")", "[", "]", "{", "}", "<", ">",
    "\"", "'", "「", "」", "【", "】",
    ".", ",", ";", ":", "?", "!", "-", "—", "…",
}


def tokenize(text: str, remove_stopwords: bool = True) -> list[str]:
    """Segment Chinese text using jieba.

    Args:
        text: Input text to segment.
        remove_stopwords: Whether to filter out stop words.

    Returns:
        List of word tokens.
    """
    words = jieba.lcut(text)
    if remove_stopwords:
        words = [w for w in words if w.strip() and w not in STOP_WORDS]
    else:
        words = [w for w in words if w.strip()]
    return words


def char_ngram_set(text: str, n: int = 3) -> set[str]:
    """Generate character n-gram set for overlap computation."""
    text = text.strip()
    if len(text) < n:
        return {text} if text else set()
    return {text[i:i+n] for i in range(len(text) - n + 1)}


def word_overlap(a: str, b: str) -> float:
    """Compute word-level overlap ratio using jieba segmentation.

    Returns overlap / min(len(words_a), len(words_b)).
    """
    words_a = set(tokenize(a))
    words_b = set(tokenize(b))
    if not words_a or not words_b:
        return 0.0
    overlap = len(words_a & words_b)
    return overlap / min(len(words_a), len(words_b))


def claims_overlap(claim_a: str, claim_b: str) -> bool:
    """Check if two claims share significant content.

    Uses jieba word segmentation + character n-gram as fallback.
    """
    a = claim_a.strip().replace("\n", " ")
    b = claim_b.strip().replace("\n", " ")
    if not a or not b:
        return False

    # Substring check
    if a in b or b in a:
        return True

    # Word-level overlap (jieba)
    words_a = set(tokenize(a))
    words_b = set(tokenize(b))
    if words_a and words_b:
        overlap = len(words_a & words_b)
        if overlap / min(len(words_a), len(words_b)) > 0.3:
            return True

    # Character 3-gram fallback
    grams_a = char_ngram_set(a, 3)
    grams_b = char_ngram_set(b, 3)
    if grams_a and grams_b:
        overlap = len(grams_a & grams_b)
        if overlap / min(len(grams_a), len(grams_b)) > 0.3:
            return True

    return False
