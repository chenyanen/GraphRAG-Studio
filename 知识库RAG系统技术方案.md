# 知识库 RAG 系统技术方案

## 一、整体架构

```
┌─────────────────────────────────────────────────────────────────────────┐
│                            用户交互层                                    │
│                    Next.js + shadcn/ui + SSE Stream                     │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
┌───────────────────────────────▼─────────────────────────────────────────┐
│                            API 网关层                                    │
│                       FastAPI + 鉴权 + 限流                              │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
┌───────────────┬───────────────┼───────────────┬─────────────────────────┐
│               │               │               │                         │
▼               ▼               ▼               ▼                         ▼
┌────────┐  ┌────────┐    ┌────────┐    ┌────────────┐           ┌────────────┐
│文档导入 │  │文档提取 │    │文本切片 │    │ 检索召回   │           │  测评体系  │
│Pipeline │  │Pipeline│    │Pipeline│    │ Retrieval  │           │ Evaluation │
└───┬────┘  └───┬────┘    └───┬────┘    └─────┬──────┘           └────────────┘
    │           │             │               │
    │     ┌─────┴─────┐      │         ┌─────┴─────┐
    │     │常规│精准│多模态│    │         │多路召回│重排│
    │     └───────────┘      │         └───────────┘
    │                        │               │
    ▼                        ▼               ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                             存储层                                       │
│  ┌────────┐  ┌──────────┐  ┌──────────┐  ┌──────┐  ┌──────────────────┐│
│  │ Qdrant │  │PostgreSQL│  │Meilisearch│  │MinIO │  │ LLM (Claude API) ││
│  │ 向量库  │  │ 关系型库  │  │ 全文检索  │  │对象库│  │ 生成模型          ││
│  └────────┘  └──────────┘  └──────────┘  └──────┘  └──────────────────┘│
└──────────────────────────────────────────────────────────────────────────┘
```

### 技术栈总览

| 层级 | 技术选型 |
|------|---------|
| 后端框架 | Python 3.11+ / FastAPI / Celery + Redis |
| 文档提取 | 常规: python-docx / openpyxl / BeautifulSoup <br> 精准: MinerU <br> 多模态: Claude Sonnet 4.6 |
| 文本向量化 | BGE-M3 (稠密+稀疏混合) |
| 向量数据库 | Qdrant |
| 关系型数据库 | PostgreSQL 16 |
| 全文检索 | Meilisearch |
| 对象存储 | MinIO |
| 重排模型 | BGE-Reranker-v2-M3 |
| 生成模型 | Claude Sonnet 4.6 (主力) / Qwen2.5-72B (备选) |
| 前端 | Next.js 14 + shadcn/ui + Vercel AI SDK |
| 测评 | RAGChecker |
| 部署 | Docker Compose (开发) / K8s (生产) |
| 可观测性 | LangFuse |

---

## 二、文档导入模块

### 功能

接收用户上传的文档，存储原始文件，创建解析任务。

### 流程

```
用户上传 → 文件校验 → 存入 MinIO → 创建文档记录(PG) → 触发解析任务(Celery) → 返回任务ID
```

### 支持格式

| 类别 | 格式 |
|------|------|
| 文档 | PDF, DOC, DOCX, MD, TXT, HTML |
| 表格 | XLSX, XLS, CSV |
| 演示 | PPT, PPTX |
| 图片 | JPG, PNG, TIFF (扫描件) |

### 核心设计

- API 接收上传，同步返回任务 ID
- Celery Worker 异步执行后续解析/切片/入库
- 文件存 MinIO，元数据存 PostgreSQL

---

## 三、文档提取模块

### 三层解析架构

```
                        文档上传
                          │
                          ▼
                   ┌─────────────┐
                   │  路由分发器   │  文件类型 + 用户指定模式
                   │  Dispatcher  │
                   └──────┬──────┘
                          │
         ┌────────────────┼────────────────┐
         ▼                ▼                ▼
  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐
  │   常规解析   │  │   精准解析   │  │  多模态解析  │
  │  Standard   │  │  Precision  │  │  Multimodal │
  │  直接库解析  │  │  MinerU     │  │  多模态 LLM │
  └──────┬──────┘  └──────┬──────┘  └──────┬──────┘
         │                │                │
         └────────────────┼────────────────┘
                          ▼
                   ┌─────────────┐
                   │  统一输出层  │
                   │  Normalizer │
                   └─────────────┘
```

### 3.1 常规解析 (Standard)

**定位**：格式规范、结构清晰的文件，直接用对应库解析。

| 文件类型 | 工具 | 输出 |
|---------|------|------|
| `.xlsx` `.xls` | openpyxl / pandas | 逐 Sheet → Markdown 表格 |
| `.csv` | pandas | DataFrame → Markdown 表格 |
| `.txt` | 直接读取 | 纯文本 |
| `.md` | 直接读取，解析 frontmatter | Markdown 文本 |
| `.doc` `.docx` | python-docx | 段落 + 表格，按 Heading 层级切分 |
| `.json` | json / pydantic | 按 schema 提取 |
| `.html` | BeautifulSoup + readability | 正文提取，去标签 |

**特点**：速度毫秒级，成本零，不处理扫描件。

### 3.2 精准解析 (Precision) — MinerU

**定位**：基于 MinerU 的一站式 PDF 深度解析，覆盖版面分析、OCR、表格、公式全链路。

#### MinerU 处理流程

```
输入文件（PDF / 需先转 PDF 的格式）
    │
    ▼
┌──────────────────────────────────────────────┐
│                 MinerU Pipeline              │
│                                              │
│  ┌──────────┐                                │
│  │ 格式预处理 │  DOCX/PPT/图片 → PDF (内置转换) │
│  └────┬─────┘                                │
│       ▼                                      │
│  ┌──────────┐                                │
│  │ 版面分析  │  DocLayout-YOLO               │
│  │ Layout   │  识别: 标题/正文/图/表/公式/页眉 │
│  └────┬─────┘                                │
│       ▼                                      │
│  ┌──────────┐                                │
│  │ OCR 识别  │  PaddleOCR                    │
│  │          │  中英文混合、手写体              │
│  └────┬─────┘                                │
│       ▼                                      │
│  ┌──────────┐                                │
│  │ 表格识别  │  表格结构还原 → HTML/Markdown   │
│  └────┬─────┘                                │
│       ▼                                      │
│  ┌──────────┐                                │
│  │ 公式识别  │  数学公式 → LaTeX              │
│  └────┬─────┘                                │
│       ▼                                      │
│  ┌──────────┐                                │
│  │ 版面还原  │  按阅读顺序重组内容              │
│  └────┬─────┘                                │
│       │                                      │
└───────┼──────────────────────────────────────┘
        ▼
  输出: Markdown + 原始图片 + 结构化 JSON
```

#### MinerU 输出能力

| 输出格式 | 内容 | 用途 |
|---------|------|------|
| **Markdown** | 完整文档，含标题层级、表格、图片引用 | 直接入库、LLM 消费 |
| **内容列表 (content_list)** | 每个元素的类型 + 内容 + 位置 | 精细控制 Chunking |
| **图片文件** | 文档中提取的所有图片 | 图文关联 |
| **布局 JSON** | 每个区域的 bbox 坐标 | 定位溯源 |

#### 适用场景

- PDF 文件（所有类型）
- 扫描件 / 影印件
- 复杂排版文档（多栏、图文混排）
- 含表格、公式的学术论文
- 用户上传的图片类文档（JPG/PNG 扫描件）

### 3.3 多模态解析 (Multimodal)

**定位**：用多模态大模型直接理解文档页面，处理复杂场景。

```
输入文件
    │
    ▼
┌──────────────┐
│  页面转图片   │  PyMuPDF / pdf2image (300 DPI)
└──────┬───────┘
       │
       ▼
┌──────────────────────────────────────────┐
│            多模态 LLM 提取                │
│  模型: Claude Sonnet 4.6 (首选)          │
│        GPT-4o (备选)                     │
│        Qwen-VL-Max (私有化部署)          │
└──────────────┬───────────────────────────┘
               │
               ▼
        结构化 JSON 输出
```

#### Prompt 模板

```
你是文档解析专家。分析图片中的文档页面，提取全部内容。

输出 JSON:
{
  "page": 页码,
  "blocks": [
    {
      "type": "title|text|table|figure|formula|handwriting",
      "level": 1,
      "content": "文本",
      "table_data": [["行","列"]],
      "figure_description": "图片描述",
      "latex": "公式"
    }
  ]
}
```

#### 适用场景

- MinerU 解析质量不满意的复杂文档
- 含大量手写批注的文档
- 需要理解图表语义
- 用户主动选择"深度解析"模式

### 3.4 三条路径对比

| 维度 | 常规解析 | 精准解析 (MinerU) | 多模态解析 |
|------|---------|------------------|-----------|
| 核心引擎 | Python 库直读 | MinerU (OCR+Layout) | 多模态 LLM |
| 速度 | 毫秒 | 秒级 | 秒~分钟 |
| 成本 | 零 | 低 (本地 GPU) | 高 (API) |
| 文字准确率 | 100% | 95-99% | 90-98% |
| 表格 | 完美 | 好 | 好 |
| 公式 | 不涉及 | LaTeX | LaTeX |
| 图片理解 | 无 | 提取图片 | 语义描述 |
| 手写体 | 不支持 | 有限 | 好 |

### 3.5 路由策略

```
用户上传文件
      │
      ▼
  文件类型判断
      │
      ├── .xlsx/.xls/.csv/.txt/.md/.doc/.docx/.json/.html
      │     → 常规解析（自动）
      │
      ├── .pdf
      │     → 用户选择:
      │         ├── "标准模式" → 精准解析 (MinerU)  ← 默认推荐
      │         └── "深度模式" → 多模态解析
      │
      └── .jpg/.png/.tiff (扫描件)
            → 精准解析 (MinerU)
```

### 3.6 统一输出格式

```python
@dataclass
class ParsedBlock:
    doc_id: str
    block_type: str          # title / text / table / figure / formula
    content: str             # 文本内容
    page: int | None
    position: dict | None    # bbox 坐标
    images: list[ImageRef]   # 关联图片
    table_data: list | None  # 表格结构化数据
    parse_method: str        # "standard" | "precision" | "multimodal"
    confidence: float | None # 置信度
    metadata: dict
```

---

## 四、文本切片模块

### 整体架构

```
                     ParsedBlock[] (统一输出层)
                            │
                            ▼
                    ┌───────────────┐
                    │   切片策略选择   │
                    └───────┬───────┘
                            │
        ┌───────────┬───────┼───────┬───────────┐
        ▼           ▼       ▼       ▼           ▼
  ┌──────────┐ ┌────────┐ ┌────────┐ ┌──────────┐
  │ 固定Token │ │ 段落切片 │ │ 父子分片 │ │ PageIndex│
  │  Fixed   │ │Paragraph│ │Parent  │ │  Page    │
  └────┬─────┘ └───┬────┘ └───┬────┘ └────┬─────┘
       │           │          │            │
       └───────────┴──────────┴────────────┘
                        │
                        ▼
                ┌───────────────────────────────────────────┐
                │         元数据增强 & 质量评估 & 入库        │
                └───────────────────────────────────────────┘
```

### 4.1 固定 Token 切片 (Fixed Token Split)

按固定 token 数切分，带 overlap 保证上下文连续性。

| 参数 | 默认值 | 说明 |
|------|-------|------|
| chunk_size | 512 | 每个 Chunk 最大 token 数 |
| overlap | 64 | 相邻 Chunk 重叠 token 数 |

**适用场景**：通用文本、MVP 阶段快速验证。

### 4.2 段落切片 (Paragraph Split)

按文档自然段落/章节结构切分，保持语义完整性。

| 参数 | 默认值 | 说明 |
|------|-------|------|
| min_chunk_size | 100 | 小于此值的段落与相邻段合并 |
| max_chunk_size | 1024 | 超过此值的段落按 token 再拆 |
| heading_level | 2 | 最大切分深度 |

**切分依据优先级**：Markdown 标题 > DOCX Heading > 空行分隔段落 > 列表项 > 表格边界

**适用场景**：结构化文档（技术文档、论文、手册）。

### 4.3 父子分片 (Parent-Child Split)

检索时用小块（子）精准匹配，送入 LLM 时附带大块（父）提供完整上下文。

```
┌──────────────────────────────────────────────┐
│              Parent Chunk                     │
│         大块 (1024-2048 tokens)               │
│         完整上下文，送入 LLM                   │
│                                               │
│   ┌──────┐  ┌──────┐  ┌──────┐  ┌──────┐    │
│   │Child1│  │Child2│  │Child3│  │Child4│    │
│   │128tok│  │128tok│  │128tok│  │128tok│    │
│   └──────┘  └──────┘  └──────┘  └──────┘    │
│   ↑ 参与 embedding 检索                       │
└──────────────────────────────────────────────┘

检索流程: Query → 检索 Child → 命中 Parent → 送入 LLM
```

| 参数 | 默认值 | 说明 |
|------|-------|------|
| parent_size | 1024 | 父块 token 数 |
| child_size | 128 | 子块 token 数 |
| child_overlap | 32 | 子块重叠 token 数 |

**适用场景**：生产环境、长文档问答、对 RAG 质量要求高的场景。

### 4.4 PageIndex 切片 (Page Index Split)

以物理页为单位切片，保留页码信息。

| 参数 | 默认值 | 说明 |
|------|-------|------|
| mode | "page_then_split" | 切片模式 |
| max_page_chunk_size | 2048 | 单页超长时再拆的最大 token 数 |
| merge_across_pages | true | 是否合并跨页段落 |
| include_page_image | true | 是否关联每页截图 |

**模式说明**：

| 模式 | 行为 |
|------|------|
| one_page_per_chunk | 整页一个 Chunk |
| page_then_split | 页内按段落再分 |
| merge_across_pages | 跨页连续段落合并 |

**适用场景**：页码敏感文档（合同、论文、审计）。

### 4.5 四种策略对比

| 维度 | 固定 Token | 段落切片 | 父子分片 | PageIndex |
|------|-----------|---------|---------|-----------|
| 语义完整性 | 低 | 高 | 高 | 中 |
| 检索精度 | 中 | 中 | **高** | 中 |
| 上下文丰富度 | 低 | 中 | **高** | 高 |
| 溯源能力 | 弱 | 中 | 中 | **强** |
| Chunk 长度均匀性 | **高** | 低 | 中 | 低 |
| 推荐场景 | MVP | 结构化文档 | 生产环境 | 页码敏感文档 |

### 4.6 策略路由

```
┌─────────────────────────────────────────────┐
│           文档类型 → 切片策略映射             │
├─────────────────────────────────────────────┤
│  结构化文档 (DOCX/MD)   →  段落切片          │
│  PDF 长文档             →  父子分片          │
│  合同/论文/审计文档      →  PageIndex        │
│  通用文本 / 快速验证     →  固定 Token        │
└─────────────────────────────────────────────┘
```

### 4.7 Chunk 元数据增强

每个 Chunk 入库前进行增强：

| 增强项 | 方式 | 用途 |
|-------|------|------|
| 摘要生成 | LLM 生成 1-2 句话摘要 | summary embedding 单独索引 |
| 关键词提取 | LLM / TF-IDF 提取 5-10 个关键词 | 关键词过滤 / BM25 增强 |
| 问题生成 | LLM 生成该 Chunk 可能回答的 3 个问题 | HyDE 检索增强 |
| 实体提取 | 人名/地名/机构/术语 | 实体级过滤 |

```python
@dataclass
class EnrichedChunk:
    text: str
    summary: str
    keywords: list[str]
    hypothetical_questions: list[str]
    entities: list[Entity]
    embeddings: dict[str, list[float]]
    # {
    #   "content": [...],     # 正文向量 (主向量)
    #   "summary": [...],     # 摘要向量
    #   "questions": [...]    # 问题向量 (HyDE)
    # }
```

### 4.8 多层索引策略

同一份文档生成多层索引：

```
一份文档
    │
    ├── L1: 文档级索引 (Document Level)
    │     文档摘要 + 标题 → embedding
    │     用途: "哪篇文档讲了XX？"
    │
    ├── L2: 章节级索引 (Section Level)
    │     章节标题 + 章节摘要 → embedding
    │     用途: "XX主题在哪一章？"
    │
    ├── L3: Chunk 级索引 (Chunk Level)  ← 主力
    │     Chunk 文本 + 摘要 → embedding
    │     用途: 精准问答
    │
    └── L4: 句子级索引 (Sentence Level)  ← 可选
          关键句子 → embedding
          用途: 精确定位、引用溯源
```

### 4.9 Chunk 关系图谱

```
Chunk A (1.1节)
  ├── next → Chunk B (1.1节续)
  ├── parent → Section "第一章 概述"
  ├── sibling → Chunk C (1.2节)
  └── references → Chunk F (3.2节)
```

| 关系类型 | 说明 | 用途 |
|---------|------|------|
| next / prev | 同一节内前后 Chunk | 检索后补充上下文 |
| parent | 所属章节 | 层级导航 |
| sibling | 同级章节其他 Chunk | 相关内容推荐 |
| references | 文内引用/交叉引用 | 追踪引用链 |
| table_context | 表格与其解释段落 | 表格问答增强 |
| image_context | 图片与其说明文字 | 图文关联 |

### 4.10 跨文档去重

```python
# 入库时去重
# 1. 精确去重: 文本 hash
# 2. 模糊去重: embedding 相似度 > 0.95

# 查询时去重
# 高度相似结果合并，每聚类只保留 top-1
```

### 4.11 切片质量评估

| 指标 | 健康范围 | 说明 |
|------|---------|------|
| 平均长度 | 200-800 tokens | 太短信息不足，太长检索不精准 |
| 长度标准差 | < 200 | Chunk 大小应相对均匀 |
| 句子边界率 | > 90% | 大部分 Chunk 应在句子边界截断 |
| 信息密度 | > 0.6 | 排除噪声内容 |
| 标题覆盖率 | > 80% | 大部分 Chunk 应能追溯到标题 |
| 内聚性 | > 0.5 | Chunk 内部语义应连贯 |

### 4.12 增量更新策略

文档修改后，不全量重新切片：

```
文档 V1: [Chunk1] [Chunk2] [Chunk3] [Chunk4] [Chunk5]
                ↑ 修改了这一段

文档 V2: [Chunk1] [Chunk2'] [Chunk3'] [Chunk4] [Chunk5]

策略: 只重新处理 Chunk2' 和 Chunk3'，其余保持不变
```

---

## 五、存储层

### 整体存储架构

```
┌──────────────────────────────────────────────────────────────────┐
│                             存储层                                │
│                                                                  │
│   ┌────────┐  ┌──────────┐  ┌──────────┐  ┌──────┐  ┌────────┐│
│   │ Qdrant │  │PostgreSQL│  │Meilisearch│  │MinIO │  │ (Neo4j) ││
│   │ 向量库  │  │ 关系型库  │  │ 全文检索  │  │对象库│  │ 图数据库 ││
│   └────────┘  └──────────┘  └──────────┘  └──────┘  └────────┘│
└──────────────────────────────────────────────────────────────────┘
```

### 5.1 向量数据库 — Qdrant

**职责**：存储 Chunk 的 embedding 向量，支持 ANN 相似检索。

#### Collection 设计

```
Collection: rag_chunks
├── Vectors:
│   ├── content_embedding (1024d)    ← 主向量
│   ├── summary_embedding (1024d)    ← 摘要向量
│   └── question_embedding (1024d)   ← 问题向量
│
└── Payload:
    ├── doc_id
    ├── chunk_id
    ├── text
    ├── summary
    ├── keywords
    ├── heading_hierarchy
    ├── page_range
    ├── block_types
    ├── token_count
    ├── split_strategy
    ├── parent_id
    ├── entities
    └── content_hash

Collection: parent_chunks (父子分片专用)
Collection: doc_level (多层索引 L1)
Collection: section_level (多层索引 L2)
```

### 5.2 关系型数据库 — PostgreSQL

#### 核心表结构

```sql
-- 文档表
CREATE TABLE documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title           TEXT NOT NULL,
    file_name       TEXT NOT NULL,
    file_type       VARCHAR(20) NOT NULL,
    file_size       BIGINT,
    file_path       TEXT NOT NULL,
    parse_method    VARCHAR(20),
    status          VARCHAR(20) DEFAULT 'pending',
    chunk_count     INTEGER DEFAULT 0,
    metadata        JSONB DEFAULT '{}',
    content_hash    VARCHAR(64),
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW(),
    indexed_at      TIMESTAMPTZ
);

-- Chunk 元数据表
CREATE TABLE chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,
    text            TEXT NOT NULL,
    summary         TEXT,
    keywords        TEXT[],
    heading_hierarchy TEXT[],
    page_range      INT[2],
    block_types     TEXT[],
    token_count     INTEGER,
    split_strategy  VARCHAR(20),
    parent_id       UUID REFERENCES chunks(id),
    content_hash    VARCHAR(64),
    position        JSONB,
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Chunk 关系表
CREATE TABLE chunk_relations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id       UUID REFERENCES chunks(id) ON DELETE CASCADE,
    target_id       UUID REFERENCES chunks(id) ON DELETE CASCADE,
    relation_type   VARCHAR(20) NOT NULL,
    metadata        JSONB DEFAULT '{}',
    UNIQUE(source_id, target_id, relation_type)
);

-- 图片表
CREATE TABLE images (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID REFERENCES documents(id) ON DELETE CASCADE,
    chunk_id        UUID REFERENCES chunks(id) ON DELETE SET NULL,
    file_path       TEXT NOT NULL,
    description     TEXT,
    page            INTEGER,
    position        JSONB,
    image_type      VARCHAR(20),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- 解析任务表
CREATE TABLE parse_tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID REFERENCES documents(id) ON DELETE CASCADE,
    status          VARCHAR(20) DEFAULT 'pending',
    parse_method    VARCHAR(20),
    progress        SMALLINT DEFAULT 0,
    error_message   TEXT,
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

### 5.3 全文检索引擎 — Meilisearch

**职责**：BM25 关键词检索，与向量检索互补。

```python
index_settings = {
    "searchableAttributes": ["text", "summary", "keywords", "heading_hierarchy"],
    "filterableAttributes": ["doc_id", "page_range", "block_types", "split_strategy", "doc_type"],
}
```

### 5.4 对象存储 — MinIO

```
bucket: rag-documents
├── originals/        # 原始上传文件
├── images/           # 提取的图片
├── pages/            # 页面截图
└── temp/             # 临时文件
```

### 5.5 各存储组件职责汇总

| 组件 | 存什么 | 查什么 |
|------|-------|-------|
| Qdrant | Chunk embedding 向量 (多向量) | 向量相似检索 (主检索路径) + Payload 过滤 |
| PostgreSQL | 文档记录、Chunk 元数据、Chunk 关系、图片记录 | 结构化查询、任务状态追踪、关系图谱查询 |
| Meilisearch | Chunk 文本 + 摘要 + 关键词 | BM25 全文检索、关键词搜索 |
| MinIO | 原始文件、图片、页面截图 | 文件存取 |

### 5.6 Chunk 入库全流程

```
切片完成的 Chunk[]
      │
      ▼
  1. 写入 PG         ← 元数据持久化
      │
      ▼
  2. Embedding        ← BGE-M3 生成 3 个向量 (content/summary/question)
      │
      ▼
  3. 写入 Qdrant      ← 向量入库
      │
      ▼
  4. 写入 Meili       ← 全文索引
      │
      ▼
  5. 图片上传 MinIO   ← 文件存取
      │
      ▼
  6. 更新状态         ← documents.status = 'indexed'
```

---

## 六、检索召回模块

### 整体架构

```
                           用户 Query
                              │
                              ▼
                    ┌───────────────────┐
                    │   查询理解层       │
                    │   Query Analysis  │
                    └─────────┬─────────┘
                              │
                    ┌─────────┼─────────┐
                    ▼         ▼         ▼
              ┌──────────┐┌──────────┐┌──────────┐
              │ 改写/扩展 ││ 意图识别  ││ 实体提取  │
              └────┬─────┘└────┬─────┘└────┬─────┘
                   └───────────┼───────────┘
                               │
                    多路召回 (Multi-Path Recall)
           ┌──────────┬────────┼────────┬──────────┐
           ▼          ▼        ▼        ▼          ▼
       ┌────────┐┌────────┐┌────────┐┌────────┐┌────────┐
       │ Dense  ││ Sparse ││Summary ││Graph   ││Multi   │
       │ 向量召回││ 关键词  ││ 摘要召回││ 图谱召回││ 层级召回│
       │ Qdrant ││ Meili  ││ Qdrant ││  PG    ││ L1→L3  │
       └───┬────┘└───┬────┘└───┬────┘└───┬────┘└───┬────┘
           └─────────┴─────────┴─────────┴─────────┘
                               │
                        ┌──────┴──────┐
                        │  RRF 融合   │
                        └──────┬──────┘
                               │
                        ┌──────┴──────┐
                        │  重排模型    │
                        │  Reranker   │
                        └──────┬──────┘
                               │
                        ┌──────┴──────┐
                        │  上下文组装  │
                        └─────────────┘
```

### 6.1 查询理解层

#### 查询改写

```
原始: "公司营收是多少"
→ 改写1: "公司2025年营业收入"
→ 改写2: "年度销售额和收入数据"
→ HyDE: "公司2025年营业收入为XX亿元"
```

#### 意图分类

| 意图类型 | 示例 | 召回策略侧重 |
|---------|------|------------|
| precise 精确查询 | "2025年Q3营收" | 关键词权重高 |
| fuzzy 模糊查询 | "公司发展情况" | 向量权重高 + 摘要召回 |
| comparison 对比查询 | "A和B的区别" | 查询分解 + 多路召回 |
| summary 总结类 | "整篇文档讲了什么" | 文档级索引 L1 |
| locating 定位类 | "第三章说了什么" | PageIndex + 标题过滤 |

#### 查询分解

```
"A和B的区别是什么" → ["A是什么", "B是什么"]
```

### 6.2 多路召回

#### 路径 1：Dense 向量召回

用 Query embedding 检索 content_embedding。同时用原始 query + 改写 query 检索。

#### 路径 2：Sparse 关键词召回 (BM25)

Meilisearch 全文检索，精确关键词命中。

#### 路径 3：Summary 摘要召回

用 query 匹配 Chunk 摘要向量。

#### 路径 4：Question 问题召回 (HyDE 增强)

用 HyDE 假设性答案匹配 Chunk 的问题向量。

#### 路径 5：层级召回 (Multi-Level)

L1 文档 → L2 章节 → L3 Chunk，逐层缩小范围。

#### 路径 6：图谱召回 (Graph Expansion)

从命中 Chunk 出发，沿关系图拉取邻居。

### 6.3 各路召回对比

| 路径 | 检索对象 | 优势 | 弱点 |
|------|---------|------|------|
| Dense 向量 | content_embedding | 语义匹配强 | 关键词精确匹配弱 |
| Sparse BM25 | 文本全文 | 精确关键词命中 | 无语义理解 |
| Summary 摘要 | summary_embedding | 概括性查询效果好 | 依赖摘要质量 |
| HyDE 问题 | question_embedding | 桥接表述差异 | 依赖 HyDE 生成质量 |
| Hierarchical 层级 | L1→L2→L3 逐层 | 全局定位准 | 多一层延迟 |
| Graph 图谱 | Chunk 关系 | 补充关联上下文 | 依赖关系完整性 |

### 6.4 RRF 融合

使用 Reciprocal Rank Fusion 合并多路结果：

```
RRF_score(doc) = Σ 1 / (k + rank_i)

k = 60 (常数)
rank_i = 该文档在第 i 路召回中的排名
```

按意图动态调整各路权重：

| 意图 | Dense | BM25 | Summary | HyDE | 层级 |
|------|-------|------|---------|------|------|
| precise | 1.0 | **1.5** | 0.8 | 0.8 | 0.8 |
| fuzzy | **1.5** | 0.8 | 1.2 | 1.2 | 0.8 |
| summary | 0.8 | 0.5 | **1.5** | 0.8 | **1.5** |

### 6.5 上下文组装

重排后的 Top-K 组装为 LLM 上下文，控制 token 预算：

```
--- Context Start ---

[来源1: 2025年年度报告.pdf, 第3页, 第四章 财务分析]
公司2025年营业收入为人民币3.2亿元...

[来源2: 产品手册v2.md, 第一章 产品概述]
公司核心产品包括...

--- Context End ---

--- Related Images ---
[图1: 2025年营收趋势图] (images/doc_001/fig_003.png)

--- Sources ---
1. 2025年年度报告.pdf, 第3-5页
2. 产品手册v2.md, 第一章
```

---

## 七、文本重排模块

### 7.1 多阶段级联重排

```
RRF 融合 Top-30
      │
      ▼
┌──────────────────┐
│ Stage 1: 粗排    │  MiniLM, 30 → 15, < 50ms
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ Stage 2: 精排    │  BGE-Reranker-v2-M3, 15 → 8, < 200ms
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ Stage 3: LLM精排 │  Claude (可选), 8 → 5, < 2s
└────────┬─────────┘
         │
         ▼
    最终 Top-5
```

### 7.2 模型选型

| 模型 | 中文效果 | 速度 | 适用场景 |
|------|---------|------|---------|
| BGE-Reranker-v2-M3 | **优秀** | 中 | 中文场景首选 |
| Jina-Reranker-v2 | 良好 | 快 | 多语言通用 |
| Cohere Rerank v3 | 良好 | 快 | 不想自部署 |
| ms-marco-MiniLM-L12 | 一般 | **极快** | 轻量场景 / 粗排 |

### 7.3 输入截断策略

Cross-Encoder 有 max_length 限制（通常 512 tokens），超长文本需处理：

- **head_tail**：保留头部 70% + 尾部 30%，丢弃中间
- **sentence**：按句子截断，保证句子完整

### 7.4 重排增强策略

| 策略 | 说明 |
|------|------|
| 新鲜度加权 | 时间敏感查询给予新文档加分 (最多 +20%) |
| 来源多样性 | 同一文档最多保留 3 条，避免来源单一 |
| 多模态加分 | 图文查询时，有图片的 Chunk 加分 (+15%) |
| 规则兜底 | 关键词命中加分、过短文本降分、纯表格轻微降分 |

### 7.5 分数归一化

重排后将分数归一化到 0-1，便于后续处理和阈值控制。

---

## 八、大模型生成模块

### 整体架构

```
                AssembledContext (上下文组装结果)
                         │
                         ▼
              ┌─────────────────────┐
              │    Prompt 组装器     │
              └─────────┬───────────┘
                        │
                        ▼
              ┌─────────────────────┐
              │    生成策略选择       │
              └─────────┬───────────┘
                        │
          ┌─────────────┼─────────────┐
          ▼             ▼             ▼
    ┌──────────┐  ┌──────────┐  ┌──────────┐
    │ 直接生成  │  │ 多步推理  │  │ 工具调用  │
    │ Direct   │  │ Chain of │  │ Tool     │
    │ Answer   │  │ Thought  │  │ Use      │
    └────┬─────┘  └────┬─────┘  └────┬─────┘
         └─────────────┼─────────────┘
                       ▼
              ┌─────────────────────┐
              │  输出解析 & 后处理   │
              └─────────┬───────────┘
                        ▼
              ┌─────────────────────┐
              │    流式响应输出       │
              │    SSE Stream       │
              └─────────────────────┘
```

### 8.1 Prompt 结构

```
┌─────────────────────────────────────────┐
│              System Prompt              │  角色定义、回答规则、输出格式
├─────────────────────────────────────────┤
│              Context Block              │  检索召回 + 重排后的文档片段
├─────────────────────────────────────────┤
│              Conversation History       │  多轮对话历史 (如有)
├─────────────────────────────────────────┤
│              User Query                 │  用户当前问题
├─────────────────────────────────────────┤
│              Output Instructions        │  输出格式约束、引用要求
└─────────────────────────────────────────┘
```

#### System Prompt

```
你是一个专业的知识库问答助手。请严格基于提供的参考资料回答用户问题。

回答规则:
1. 忠实于原文: 只基于提供的参考资料回答，不要编造信息
2. 明确引用: 回答中需标注信息来源，格式为 [来源N]
3. 区分确定与不确定: 有依据直接回答，无依据说明"未提及"
4. 图文结合: 如有图片引用，在回答中说明
5. 结构化输出: 使用 Markdown 格式
```

### 8.2 生成策略路由

| 意图 | 策略 | 说明 |
|------|------|------|
| 简单事实查询 | Direct | 一步到位 |
| 复杂推理 / 多来源综合 | Chain of Thought | 先分析再回答 |
| 需要计算 / 查询外部数据 | Tool Use | 调用工具 |

#### Chain of Thought 流程

```
Step 1: 分析参考资料 → 列出关键信息要点
Step 2: 基于分析 → 生成最终答案
```

#### 可注册工具

| 工具名 | 功能 | 场景 |
|-------|------|------|
| doc_lookup | 按页码精确定位文档内容 | "第3页说了什么" |
| table_query | 结构化表格查询 | "营收最高的年份" |
| calculator | 数值计算 | "同比增长率" |
| image_display | 返回图片展示指令 | "给我看看图表" |

### 8.3 LLM 选型

| 场景 | 推荐模型 | 理由 |
|------|---------|------|
| 主力生成 | Claude Sonnet 4.6 | 质量/速度/成本最优平衡 |
| 复杂推理 | Claude Opus 4.7 | 长链推理能力最强 |
| 私有化部署 | Qwen2.5-72B-Instruct | 中文能力强 |
| 轻量任务 | Claude Haiku 4.5 | 摘要/分类等简单任务 |

### 8.4 流式输出 (SSE)

```
事件流:
  event: source    → 先返回来源信息（前端立即展示引用）
  event: token     → 逐句返回生成内容
  event: image     → 返回图片引用
  event: done      → 结束标记 (含幻觉分数、策略信息)
  event: error     → 错误信息
```

### 8.5 输出后处理

| 处理项 | 说明 |
|-------|------|
| 引用规范化 | 确保 [来源N] 格式统一，移除无效引用 |
| 图片引用替换 | 将图片引用替换为可展示的格式 |
| 幻觉检测 | 检查回答中的关键事实是否在上下文中有依据 |
| 安全过滤 | 过滤敏感/有害内容 |

### 8.6 多轮对话处理

```
对话历史:
  Q: 公司2025年营收是多少？
  A: 公司2025年营收3.2亿元。

用户最新问题: 那研发投入呢？

查询改写: "公司2025年研发投入是多少？"  ← 消解指代
```

- 对话历史截断：最多 10 轮，最多 2000 tokens
- 指代消解：含"它"、"这个"、"上面"等代词时，先改写再检索

### 8.7 异常处理与降级

```
主模型 (Claude Sonnet) → 失败 → 降级模型 (Qwen2.5-72B) → 失败 → 兜底提示
```

- 超时：60s
- 重试：2 次，指数退避
- 最终兜底："抱歉，当前服务繁忙，请稍后重试。"

---

## 九、测评体系 (RAGChecker)

### 9.1 RAGChecker 核心原理

将回答拆解为原子声明 (atomic claims)，逐条与检索上下文和参考答案交叉比对。

```
参考答案: "公司2025年营收3.2亿元，研发投入1.2亿元，净利润5800万元"
生成回答: "公司2025年营收3.2亿元，净利润约6000万元"

拆解为 Claims:
  Claim 1: "公司2025年营收3.2亿元"    → ✅ 有依据，正确
  Claim 2: "净利润约6000万元"         → ⚠️ 有依据，但不精确
  Claim 3: "研发投入1.2亿元"          → ❌ 未提及 (漏召回)
```

### 9.2 评估维度

```
                        RAGChecker 评估体系
                              │
            ┌─────────────────┼─────────────────┐
            ▼                 ▼                 ▼
    ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
    │  检索评估     │  │  生成评估     │  │  端到端评估   │
    │  Retriever   │  │  Generator   │  │  Overall     │
    └──────┬───────┘  └──────┬───────┘  └──────┬───────┘
           │                 │                 │
     ┌─────┼─────┐    ┌─────┼─────┐     ┌─────┼─────┐
     ▼     ▼     ▼    ▼     ▼     ▼     ▼     ▼     ▼
   精度  召回率  噪声  忠实度 幻觉  自知  Precision Recall  F1
```

#### 检索评估指标

| 指标 | 含义 |
|------|------|
| Context Precision | 检索到的上下文中，与问题相关的比例 |
| Context Recall | 相关信息被检索到的比例 |
| Noise Sensitivity | 对噪声上下文的敏感程度 |

#### 生成评估指标

| 指标 | 含义 |
|------|------|
| Faithfulness | 回答是否忠实于检索到的上下文 |
| Hallucination | 幻觉程度 (无依据但错误的 claims) |
| Self-knowledge | 模型用自身知识回答的比例 |
| Relevance | 回答与问题的相关性 |

#### 端到端指标

| 指标 | 含义 |
|------|------|
| Overall Precision | 生成回答中正确 claims 的比例 |
| Overall Recall | 参考答案中被覆盖的 claims 比例 |
| Overall F1 | Precision 和 Recall 的调和平均 |

### 9.3 评估流程

```
1. 准备评测数据集 (Ground Truth)
      │
      ▼
2. 运行 RAG 管线 (对每个 query 跑完整流程)
      │
      ▼
3. RAGChecker 自动评估 (Claim 拆解 → 对齐 → 指标计算)
      │
      ▼
4. 诊断分析 (定位检索/生成问题根因)
      │
      ▼
5. 人工评估 (补充自动评估难以覆盖的维度)
      │
      ▼
6. 输出报告 (指标仪表盘 + 回归检测 + 改进建议)
```

### 9.4 评测数据集构建

| 方式 | 说明 | 特点 |
|------|------|------|
| 人工编写 | 领域专家编写 Q&A 对 | 质量最高，成本最高 |
| LLM 辅助 + 人工审核 | LLM 生成 → 人工修正 | 效率和质量平衡 |
| 真实对话日志 | 用户实际提问 → 人工标注 | 最贴近真实场景 |
| 现有 benchmark | MUSIQUE / HotpotQA 等 | 快速启动 |

### 9.5 诊断分析

#### 问题分类与定位

```
检索问题:
  Context Recall 低  → 漏召回 → 检查 embedding 模型、切片策略
  Context Precision 低 → 噪声多 → 检查重排模型、top_k、过滤策略
  Noise Sensitivity 高 → 被噪声误导 → 检查 prompt 噪声处理指令

生成问题:
  Faithfulness 低 → 不忠实 → 检查 prompt 指令、temperature
  Hallucination 高 → 编造信息 → 强化 prompt 约束、降低 temperature
  Self-knowledge 高 → 用自身知识 → 强调"只基于参考资料"
```

#### 失败模式分类

| 模式 | 判断条件 |
|------|---------|
| missed_retrieval | Context Recall < 0.5 |
| noisy_retrieval | Context Precision < 0.4 |
| hallucination | Hallucination > 0.3 |
| unfaithful_generation | Faithfulness < 0.5 |
| incomplete_answer | Overall Recall < 0.4 |

### 9.6 指标目标值

| 指标 | 目标值 | 说明 |
|------|-------|------|
| Context Precision | > 0.7 | 检索结果中相关内容占比 |
| Context Recall | > 0.8 | 相关信息被检索到的比例 |
| Faithfulness | > 0.9 | 回答忠实于上下文 |
| Hallucination | < 0.1 | 幻觉率控制在 10% 以下 |
| Overall F1 | > 0.75 | 端到端综合得分 |
| Self-knowledge | < 0.15 | 少用模型自身知识 |

### 9.7 CI/CD 集成

评测融入开发流程，防止 RAG 质量退化：

```
PR 触发 → 运行 RAGChecker → 与 baseline 对比 → 输出报告到 PR 评论
                                                      │
                                              允许 5% 波动
                                              超过则阻断合并
```

### 9.8 人工评估补充

| 评分维度 | 说明 |
|---------|------|
| answer_accuracy | 回答准确性 (1-5) |
| answer_completeness | 回答完整性 (1-5) |
| answer_relevance | 回答相关性 (1-5) |
| source_quality | 来源质量 (1-5) |
| overall_satisfaction | 整体满意度 (1-5) |

---

## 十、部署方案

### Docker Compose (开发环境)

```yaml
services:
  qdrant:
    image: qdrant/qdrant:v1.12.0
    ports: ["6333:6333"]
    volumes: ["qdrant_data:/qdrant/storage"]

  postgres:
    image: postgres:16-alpine
    ports: ["5432:5432"]
    environment:
      POSTGRES_DB: rag
      POSTGRES_USER: rag
      POSTGRES_PASSWORD: ${PG_PASSWORD}
    volumes: ["pg_data:/var/lib/postgresql/data"]

  meilisearch:
    image: getmeili/meilisearch:v1.11
    ports: ["7700:7700"]
    environment:
      MEILI_MASTER_KEY: ${MEILI_KEY}
    volumes: ["meili_data:/meili_data"]

  minio:
    image: minio/minio
    ports: ["9000:9000", "9001:9001"]
    command: server /data --console-address ":9001"
    volumes: ["minio_data:/data"]

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]

  api:
    build: .
    ports: ["8000:8000"]
    depends_on: [qdrant, postgres, meilisearch, minio, redis]

  worker:
    build: .
    command: celery -A app.worker worker
    depends_on: [redis, postgres]
```

---

## 十一、开发路线

| 阶段 | 内容 | 周期 |
|------|------|------|
| **P0 — MVP** | 常规解析 + 固定Token切片 + Dense召回 + 直接生成 + 简单UI | 2-3 周 |
| **P1 — 提取增强** | MinerU精准解析 + 多模态解析 + 统一输出层 | 2 周 |
| **P2 — 切片增强** | 段落切片 + PageIndex + 元数据增强 + 多层索引 | 2 周 |
| **P3 — 检索增强** | 混合检索 + RRF融合 + 重排 + 查询改写 | 2 周 |
| **P4 — 生成增强** | 多策略生成 + 多轮对话 + 流式输出 + 幻觉检测 | 1-2 周 |
| **P5 — 质量保障** | RAGChecker测评 + 诊断分析 + CI/CD集成 | 2 周 |
| **P6 — 生产化** | 权限管理 + 监控告警 + 性能优化 + 增量更新 | 持续 |

---

## 十二、框架选型

### 结论：自建 + 底层 SDK，不用 LangChain / LlamaIndex 主框架

### 12.1 为什么不用框架

| 原因 | 说明 |
|------|------|
| 定制程度高 | 我们的 6 路召回 + RRF 融合 + 级联重排等设计，框架抽象无法直接表达 |
| 调试困难 | 框架抽象层多，出问题难定位 |
| 升级风险 | LangChain API 变动频繁，LlamaIndex 也有 breaking changes |
| 无必要开销 | 我们的设计已足够完整，不需要框架"替我们想" |

### 12.2 框架对比（参考）

| 维度 | LangChain | LlamaIndex | 自建 |
|------|-----------|------------|------|
| RAG 适配度 | 中 | 高 | **最高** |
| 自定义灵活度 | 中 | 中 | **最高** |
| 调试难度 | 高 | 中 | **低** |
| 升级风险 | 高 | 中 | **无** |
| 更适合场景 | Agent 应用 | RAG 快速搭建 | 生产级定制系统 |

### 12.3 借用的底层库

不使用框架主干，只在局部用独立工具/SDK：

| 环节 | 库 | 说明 |
|------|---|------|
| PDF 解析 | MinerU | 独立工具 |
| DOCX 解析 | python-docx | 独立工具 |
| Excel 解析 | openpyxl / pandas | 独立工具 |
| HTML 解析 | BeautifulSoup4 / readability | 独立工具 |
| Embedding | sentence-transformers / BGE-M3 SDK | 模型推理 |
| 向量数据库 | qdrant-client | 官方 SDK |
| 关系型数据库 | asyncpg / psycopg2 | 官方 SDK |
| 全文检索 | meilisearch-python | 官方 SDK |
| 对象存储 | minio | 官方 SDK |
| LLM | anthropic / openai SDK | 官方 SDK |
| RAGChecker | ragchecker | 独立评估工具 |
| 任务队列 | celery + redis | 独立工具 |

所有依赖均为**底层 SDK**，无框架抽象层，API 稳定，升级无感。

---

## 十三、项目结构

```
rag-system/
│
├── app/
│   ├── __init__.py
│   ├── main.py                       # FastAPI 应用入口
│   ├── config.py                     # 全局配置
│   ├── dependencies.py               # 依赖注入
│   │
│   ├── api/                          # API 路由层
│   │   ├── __init__.py
│   │   ├── routes/
│   │   │   ├── documents.py          # 文档上传/管理 API
│   │   │   ├── chat.py               # 对话 API (SSE 流式)
│   │   │   ├── search.py             # 检索 API
│   │   │   ├── evaluation.py         # 测评 API
│   │   │   └── admin.py              # 管理后台 API
│   │   └── middleware/
│   │       ├── auth.py               # 鉴权
│   │       ├── rate_limit.py         # 限流
│   │       └── logging.py            # 请求日志
│   │
│   ├── models/                       # 数据模型 (Pydantic)
│   │   ├── __init__.py
│   │   ├── document.py               # 文档模型
│   │   ├── chunk.py                  # Chunk 模型
│   │   ├── query.py                  # 查询模型
│   │   ├── response.py               # 响应模型
│   │   └── evaluation.py             # 评测模型
│   │
│   ├── ingestion/                    # 文档导入模块
│   │   ├── __init__.py
│   │   ├── uploader.py               # 文件上传处理
│   │   ├── validator.py              # 文件校验
│   │   └── task_manager.py           # 异步任务管理
│   │
│   ├── extraction/                   # 文档提取模块 (三条路径)
│   │   ├── __init__.py
│   │   ├── router.py                 # 路由分发器 (Dispatcher)
│   │   ├── normalizer.py             # 统一输出层
│   │   │
│   │   ├── standard/                 # 常规解析
│   │   │   ├── __init__.py
│   │   │   ├── docx_parser.py        # DOCX 解析
│   │   │   ├── excel_parser.py       # Excel 解析
│   │   │   ├── markdown_parser.py    # Markdown 解析
│   │   │   ├── html_parser.py        # HTML 解析
│   │   │   ├── text_parser.py        # 纯文本解析
│   │   │   └── csv_parser.py         # CSV 解析
│   │   │
│   │   ├── precision/                # 精准解析 (MinerU)
│   │   │   ├── __init__.py
│   │   │   ├── mineru_pipeline.py    # MinerU 主流程
│   │   │   ├── pdf_converter.py      # 非 PDF 格式转 PDF
│   │   │   └── result_parser.py      # MinerU 输出解析
│   │   │
│   │   └── multimodal/               # 多模态解析
│   │       ├── __init__.py
│   │       ├── page_renderer.py      # 页面转图片
│   │       ├── llm_extractor.py      # LLM 视觉提取
│   │       └── prompts.py            # 提取 Prompt 模板
│   │
│   ├── chunking/                     # 文本切片模块
│   │   ├── __init__.py
│   │   ├── pipeline.py               # 切片主流程
│   │   ├── router.py                 # 策略路由
│   │   │
│   │   ├── strategies/               # 4 种切片策略
│   │   │   ├── __init__.py
│   │   │   ├── base.py               # 策略基类
│   │   │   ├── fixed_token.py        # 固定 Token 切片
│   │   │   ├── paragraph.py          # 段落切片
│   │   │   ├── parent_child.py       # 父子分片
│   │   │   └── page_index.py         # PageIndex 切片
│   │   │
│   │   ├── enricher/                 # 元数据增强
│   │   │   ├── __init__.py
│   │   │   ├── summarizer.py         # 摘要生成
│   │   │   ├── keyword_extractor.py  # 关键词提取
│   │   │   ├── question_generator.py # 问题生成 (HyDE)
│   │   │   └── entity_extractor.py   # 实体提取
│   │   │
│   │   ├── quality/                  # 切片质量评估
│   │   │   ├── __init__.py
│   │   │   ├── evaluator.py          # 质量评估器
│   │   │   └── metrics.py            # 质量指标定义
│   │   │
│   │   └── dedup/                    # 去重
│   │       ├── __init__.py
│   │       └── deduplicator.py       # 精确+模糊去重
│   │
│   ├── storage/                      # 存储层
│   │   ├── __init__.py
│   │   ├── qdrant_store.py           # 向量数据库
│   │   ├── postgres_store.py         # 关系型数据库
│   │   ├── meilisearch_store.py      # 全文检索
│   │   ├── minio_store.py            # 对象存储
│   │   ├── graph_store.py            # 图谱查询 (PG 实现)
│   │   └── ingestion_pipeline.py     # 入库全流程
│   │
│   ├── retrieval/                    # 检索召回模块
│   │   ├── __init__.py
│   │   ├── pipeline.py               # 检索主流程
│   │   │
│   │   ├── query_analysis/           # 查询理解层
│   │   │   ├── __init__.py
│   │   │   ├── analyzer.py           # 查询分析器
│   │   │   ├── rewriter.py           # 查询改写
│   │   │   ├── intent_classifier.py  # 意图分类
│   │   │   ├── entity_recognizer.py  # 实体识别
│   │   │   └── decomposer.py         # 查询分解
│   │   │
│   │   ├── recallers/                # 6 路召回
│   │   │   ├── __init__.py
│   │   │   ├── base.py               # 召回器基类
│   │   │   ├── dense_recaller.py     # Dense 向量召回
│   │   │   ├── sparse_recaller.py    # Sparse BM25 召回
│   │   │   ├── summary_recaller.py   # Summary 摘要召回
│   │   │   ├── question_recaller.py  # Question HyDE 召回
│   │   │   ├── hierarchical.py       # 层级召回
│   │   │   └── graph_recaller.py     # 图谱召回
│   │   │
│   │   ├── fusion/                   # 融合排序
│   │   │   ├── __init__.py
│   │   │   └── rrf_fuser.py          # RRF 融合
│   │   │
│   │   └── context/                  # 上下文组装
│   │       ├── __init__.py
│   │       └── assembler.py          # 上下文组装器
│   │
│   ├── reranking/                    # 重排模块
│   │   ├── __init__.py
│   │   ├── pipeline.py               # 重排主流程
│   │   ├── cross_encoder.py          # Cross-Encoder 重排
│   │   ├── llm_reranker.py           # LLM 重排
│   │   ├── cascading.py              # 级联重排
│   │   ├── truncator.py              # 文本截断策略
│   │   └── boosters.py               # 增强策略 (新鲜度/多样性/规则)
│   │
│   ├── generation/                   # 生成模块
│   │   ├── __init__.py
│   │   ├── pipeline.py               # 生成主流程
│   │   ├── prompt_builder.py         # Prompt 组装
│   │   ├── router.py                 # 策略路由
│   │   │
│   │   ├── strategies/               # 3 种生成策略
│   │   │   ├── __init__.py
│   │   │   ├── direct.py             # 直接生成
│   │   │   ├── chain_of_thought.py   # 多步推理
│   │   │   └── tool_use.py           # 工具调用
│   │   │
│   │   ├── streaming/                # 流式输出
│   │   │   ├── __init__.py
│   │   │   └── sse_handler.py        # SSE 事件处理
│   │   │
│   │   ├── post_processor.py         # 输出后处理
│   │   ├── conversation.py           # 多轮对话管理
│   │   ├── fallback.py               # 异常降级
│   │   └── prompts/                  # Prompt 模板
│   │       ├── system.py             # System Prompt
│   │       ├── rewrite.py            # 改写 Prompt
│   │       └── hyde.py               # HyDE Prompt
│   │
│   ├── evaluation/                   # 测评模块
│   │   ├── __init__.py
│   │   ├── pipeline.py               # 测评主流程
│   │   │
│   │   ├── ragchecker/               # RAGChecker 评估
│   │   │   ├── __init__.py
│   │   │   ├── evaluator.py          # RAGChecker 封装
│   │   │   └── metrics.py            # 指标定义
│   │   │
│   │   ├── diagnosis/                # 诊断分析
│   │   │   ├── __init__.py
│   │   │   ├── reporter.py           # 诊断报告
│   │   │   └── failure_analyzer.py   # 失败模式分析
│   │   │
│   │   ├── human_eval/               # 人工评估
│   │   │   ├── __init__.py
│   │   │   ├── manager.py            # 人工评估管理
│   │   │   └── alignment.py          # 自动-人工对齐
│   │   │
│   │   ├── data_generator.py         # 评测数据生成
│   │   └── regression.py             # 回归检测
│   │
│   └── llm/                          # LLM 客户端封装
│       ├── __init__.py
│       ├── client.py                 # 统一 LLM 接口
│       ├── claude.py                 # Claude API
│       ├── qwen.py                   # Qwen (本地部署)
│       └── embedder.py               # Embedding 模型
│
├── eval/                             # 测评数据与配置
│   ├── datasets/                     # 评测数据集
│   │   ├── benchmark_v1.json
│   │   └── ...
│   ├── results/                      # 评估结果
│   └── configs/                      # 评估配置
│
├── prompts/                          # Prompt 模板 (外部化)
│   ├── system/
│   ├── extraction/
│   ├── generation/
│   └── evaluation/
│
├── migrations/                       # 数据库迁移
│   ├── 001_init.sql
│   └── ...
│
├── tests/                            # 测试
│   ├── unit/
│   │   ├── test_extraction/
│   │   ├── test_chunking/
│   │   ├── test_retrieval/
│   │   ├── test_reranking/
│   │   └── test_generation/
│   ├── integration/
│   │   ├── test_pipeline.py          # 端到端管线测试
│   │   └── test_storage.py           # 存储层集成测试
│   └── conftest.py
│
├── scripts/                          # 脚本
│   ├── init_db.py                    # 初始化数据库
│   ├── run_eval.py                   # 运行评估
│   ├── seed_data.py                  # 导入测试数据
│   └── benchmark.py                  # 性能基准测试
│
├── docker/                           # Docker 配置
│   ├── Dockerfile
│   ├── Dockerfile.worker
│   └── nginx.conf
│
├── docker-compose.yml                # 开发环境
├── docker-compose.prod.yml           # 生产环境
├── pyproject.toml                    # 项目配置 & 依赖
├── .env.example                      # 环境变量模板
└── README.md
```

### 13.1 模块依赖关系

```
api (路由层)
 │
 ├── ingestion (文档导入)
 │    └── extraction (文档提取)
 │         └── chunking (文本切片)
 │              └── storage (存储层)
 │
 ├── retrieval (检索召回)
 │    ├── storage (读取)
 │    └── reranking (重排)
 │         └── generation (生成)
 │
 └── evaluation (测评)
      ├── retrieval (调用检索)
      └── generation (调用生成)
```

### 13.2 数据流全景

```
用户上传文档
    │
    ▼
ingestion.uploader          → MinIO (存储原文件)
    │                         → PostgreSQL (文档记录)
    ▼
extraction.router           → 分发到 standard / precision / multimodal
    │
    ▼
extraction.normalizer       → 统一 ParsedBlock[]
    │
    ▼
chunking.pipeline           → 选择策略 → 切片
    │
    ▼
chunking.enricher           → 摘要/关键词/问题/实体
    │
    ▼
chunking.quality            → 质量检查
    │
    ▼
storage.ingestion_pipeline  → PostgreSQL (元数据)
    │                         → Qdrant (向量)
    │                         → Meilisearch (全文)
    │                         → MinIO (图片)
    │
    ▼
文档状态 → indexed


用户提问
    │
    ▼
retrieval.query_analysis    → 改写/意图/实体/分解
    │
    ▼
retrieval.recallers          → 6 路并行召回
    │
    ▼
retrieval.fusion             → RRF 融合
    │
    ▼
reranking.pipeline           → 级联重排
    │
    ▼
retrieval.context            → 上下文组装
    │
    ▼
generation.prompt_builder   → Prompt 组装
    │
    ▼
generation.strategies        → Direct / CoT / ToolUse
    │
    ▼
generation.streaming         → SSE 流式输出
    │
    ▼
generation.post_processor    → 后处理 (引用/幻觉检测)
    │
    ▼
返回用户
```

---

## 十四、方案对比分析

### 14.1 与主流开源产品横向对比

| 维度 | 我们的方案 | RAGFlow | Dify | FastGPT |
|------|-----------|---------|------|---------|
| **文档解析** | 三层分流 (常规/MinerU/多模态) | DeepDoc 自研 | 基础解析 | 基础解析 |
| **切片策略** | 4种 + 6层增强 | 多模板 (通用/论文/法律等) | 基础分片 | 可配置分片 |
| **检索召回** | 6路召回 + RRF | 向量 + BM25 + Graph | 基础检索 | 语义/全文/混合 |
| **重排** | 级联重排 (粗排→精排→LLM) | Reranker | 基础重排 | 基础重排 |
| **生成** | 3种策略 + 流式 + 幻觉检测 | LLM 生成 | 工作流编排 | 工作流编排 |
| **测评** | RAGChecker (Claim级) | 基础评估 | 基础评估 | 基础评估 |
| **Agent/工作流** | 无 | 有 (2025新增) | **强** | 有 |
| **可视化编排** | 无 | 有 | **强** | 有 |
| **部署复杂度** | 高 (自建) | 中 | 低 | **最低** |

### 14.2 方案优势

#### 文档解析深度 — 领先

| 方案 | 解析能力 |
|------|---------|
| **我们的方案** | 三条路径明确分流: 常规(零成本) / MinerU(OCR+版面+表格+公式全链路) / 多模态LLM(兜底) |
| RAGFlow | DeepDoc 自研，能力接近，但路径不清晰 |
| Dify | 基础解析，深度不足 |
| FastGPT | 基础解析，深度不足 |

#### 切片策略 — 最完整

| 方案 | 切片能力 |
|------|---------|
| **我们的方案** | 4种策略 (固定Token/段落/父子/PageIndex) + 6层增强 (摘要/关键词/问题/实体/多层索引/关系图谱) |
| RAGFlow | 多模板 + 父子chunk，但无多层索引、无关系图谱 |
| Dify | 基础分片 |
| FastGPT | 可配置分片 |

#### 检索召回 — 最精细

| 方案 | 召回能力 |
|------|---------|
| **我们的方案** | 6路并行召回 (Dense/BM25/Summary/HyDE/层级/图谱) + RRF融合 + 意图感知权重 |
| RAGFlow | 向量 + BM25 + Graph (3路) |
| Dify | 基础检索 (1-2路) |
| FastGPT | 混合检索 (2路) |

#### 重排 — 最细致

| 方案 | 重排能力 |
|------|---------|
| **我们的方案** | 3阶级联 (MiniLM→BGE-Reranker→LLM) + 增强策略 (新鲜度/多样性/多模态/规则) |
| RAGFlow | 单级 Reranker |
| Dify | 基础重排 |
| FastGPT | 基础重排 |

#### 测评体系 — 最专业

| 方案 | 测评能力 |
|------|---------|
| **我们的方案** | RAGChecker Claim级拆解: 检索指标 + 生成指标 + 端到端指标 + 诊断分析 + 失败模式分类 + CI/CD集成 |
| RAGFlow | 基础评估 |
| Dify | 基础评估 |
| FastGPT | 基础评估 |

### 14.3 方案不足

#### Agent / 工作流编排 — 缺失

| 方案 | Agent 能力 |
|------|-----------|
| 我们的方案 | 无 |
| RAGFlow | 2025 新增 Agent/Flow |
| Dify | 可视化工作流编排 (核心优势) |
| FastGPT | 工作流节点 |

**影响**：无法支持复杂的多步骤任务（如"先查A文档，再对比B文档，最后生成报告"）。

**建议**：后续可加轻量 Agent 层，基于 LangGraph 或自建状态机。

#### 可视化管理界面 — 缺失

| 方案 | 管理界面 |
|------|---------|
| 我们的方案 | 需自建 |
| RAGFlow | 内置管理界面 |
| Dify | 完整 UI |
| FastGPT | 完整 UI |

**影响**：开发成本增加，需额外开发文档管理、对话界面、测评面板等前端。

#### 部署复杂度 — 较高

| 方案 | 部署方式 |
|------|---------|
| 我们的方案 | 需自行组装 5 个组件 (Qdrant/PG/Meili/MinIO/Redis) |
| RAGFlow | Docker Compose 一键启动 |
| Dify | Docker Compose 一键启动 |
| FastGPT | 一键部署到 Sealos |

#### 多渠道接入 — 缺失

| 方案 | 渠道接入 |
|------|---------|
| 我们的方案 | 仅 API |
| FastGPT | 飞书/微信/企微等多渠道 |
| Dify | API + 嵌入 + 多渠道 |

### 14.4 与业界最佳实践对齐度

| 最佳实践 (2025) | 是否覆盖 | 说明 |
|----------------|---------|------|
| Hybrid Search (向量+BM25) | ✅ | 6路召回中的 Dense + Sparse |
| Reranking (Cross-Encoder) | ✅ | 级联重排，比大多数方案更细 |
| HyDE (假设性文档嵌入) | ✅ | Question 召回路 |
| Multi-Query (查询改写) | ✅ | 查询理解层 |
| Parent-Child Chunking | ✅ | 父子分片策略 |
| Graph RAG (知识图谱) | ✅ | 图谱召回 + 关系图谱 |
| Agentic RAG | ❌ | 未设计 Agent 层 |
| Contextual Retrieval | ✅ | Chunk 元数据增强 (摘要/关键词) |
| Evaluation (RAGAS/RAGChecker) | ✅ | RAGChecker Claim级评估 |
| Query Routing | ✅ | 意图分类 → 策略路由 |
| Multi-modal RAG | ✅ | 多模态解析 + 图片关联 |
| Streaming Output | ✅ | SSE 流式输出 |
| Hallucination Detection | ✅ | 输出后处理中的幻觉检测 |

**对齐度：12/13 ≈ 92%**，仅缺 Agentic RAG。

### 14.5 综合评价

```
┌─────────────────────────────────────────────────────────────┐
│                    方案综合评价                               │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  技术深度:     ⭐⭐⭐⭐⭐  顶级 (超越所有开源方案)           │
│  检索质量:     ⭐⭐⭐⭐⭐  6路召回 + 级联重排，业界领先       │
│  文档解析:     ⭐⭐⭐⭐⭐  三层分流，与 RAGFlow 同级          │
│  切片策略:     ⭐⭐⭐⭐⭐  4策略 + 6增强，最完整              │
│  测评体系:     ⭐⭐⭐⭐⭐  RAGChecker Claim级，最专业         │
│  生成质量:     ⭐⭐⭐⭐   多策略 + 幻觉检测，良好             │
│                                                             │
│  开箱即用:     ⭐⭐        需自建，不如 Dify/FastGPT          │
│  Agent 能力:   ⭐          缺失                              │
│  可视化界面:   ⭐          需自建                            │
│  运维复杂度:   ⭐⭐        5个组件，中等                      │
│                                                             │
│  总体定位:     生产级 RAG 引擎，适合对质量有高要求的场景      │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### 14.6 定位对比

```
             技术深度
                ▲
                │
          我们的方案 ★
                │
        RAGFlow ★
                │
                │
                │
                │    ★ Dify
                │
                │         ★ FastGPT
                │
                └──────────────────────────→ 开箱即用
```

- **追求开箱即用、快速上线** → Dify / FastGPT
- **追求文档解析质量** → RAGFlow
- **追求 RAG 全链路质量最优、深度定制** → 我们的方案

### 14.7 补强建议

| 优先级 | 补强项 | 说明 |
|-------|-------|------|
| **高** | 展示层设计 | 前端界面尚未展开设计 |
| **中** | Agent 层 | 基于 LangGraph 或自建状态机，支持多步骤任务 |
| **低** | 多渠道接入 | 飞书/微信等渠道适配器 |
