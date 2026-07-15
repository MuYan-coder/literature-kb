# literature-kb

`literature-kb` 是第一阶段文献证据知识库。它从已有 MySQL 文献源表读取论文元数据，将 PDF 交给外部 GROBID 服务解析为结构化 TEI/章节/段落，再生成 evidence chunks，写入 OpenSearch，最后通过 FastAPI 和 Streamlit 提供关键词、向量和混合检索。

本项目不接管 GROBID、OpenSearch 或 MySQL 的部署；这些外部服务由使用者手动启动和维护。

## 项目目标

第一阶段目标是把已有文献表中的论文转成可检索的证据片段：

- 不修改 MySQL 源表，只读取源表字段。
- 使用 `literature_kb_` 前缀项目表保存同步、解析、chunk 和索引任务状态。
- 通过 GROBID 解析 PDF，保留标题、摘要、作者、章节、段落、图表说明、参考文献、页码和坐标信息。
- 生成可追溯的 chunks，并把 `title + section_title + text` 生成 embedding 后同步到 OpenSearch。
- 提供 CLI、FastAPI `/api/search` 和 Streamlit UI 三种检索入口。

## 第一阶段范围

已覆盖的第一阶段能力：

- 项目框架、配置、日志和健康检查。
- 源 MySQL 与项目 MySQL 连接检查。
- 项目运行表 SQL 预览和创建。
- 源表论文元数据同步到 `literature_kb_papers`。
- PDF 本地缓存解析和 GROBID TEI 落盘。
- GROBID 结构化结果写入项目表。
- evidence chunks 生成和 prev/next 关系维护。
- OpenSearch 索引初始化、embedding 生成、chunks 同步。
- keyword、vector、hybrid 检索。
- FastAPI 检索 API 和 Streamlit 检索界面。

当前阶段不包含用户认证、异步任务队列、批量调度 UI、权限管理或生产部署编排。

## conda 环境创建

```bash
conda env create -f environment.yml
conda activate literature-kb
```

如果环境已存在并需要补依赖，可在激活环境后运行：

```bash
pip install -r requirements.txt
```

## .env 配置

项目通过根目录 `.env` 读取配置。不要把真实密码提交到版本库。最小配置示例：

```dotenv
APP_NAME=literature-kb
APP_ENV=dev
LOG_LEVEL=INFO

SOURCE_DATABASE_URL=mysql+pymysql://user:password@host:3306/source_db?charset=utf8mb4
SOURCE_PAPER_TABLE=papers
APP_DATABASE_URL=mysql+pymysql://user:password@host:3306/app_db?charset=utf8mb4
APP_TABLE_PREFIX=literature_kb_

SOURCE_FIELD_PAPER_ID=id
SOURCE_FIELD_TITLE=title
SOURCE_FIELD_ABSTRACT=abstract
SOURCE_FIELD_KEYWORDS=keywords
SOURCE_FIELD_AUTHORS=authors
SOURCE_FIELD_INSTITUTIONS=institutions
SOURCE_FIELD_YEAR=year
SOURCE_FIELD_VENUE=venue
SOURCE_FIELD_DOI=doi
SOURCE_FIELD_URL=url
SOURCE_FIELD_PDF_PATH=pdf_path
SOURCE_FIELD_LANGUAGE=language
SOURCE_PAPER_SQL=

GROBID_BASE_URL=http://localhost:8070
GROBID_TIMEOUT_SECONDS=180

OPENSEARCH_HOST=http://localhost:9200
OPENSEARCH_USERNAME=
OPENSEARCH_PASSWORD=
OPENSEARCH_INDEX=literature_chunks_v1
OPENSEARCH_VERIFY_CERTS=false

EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2
EMBEDDING_DIM=384
EMBEDDING_BATCH_SIZE=32

LLM_API_KEY=
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=
LLM_TIMEOUT_SECONDS=120
LLM_TEMPERATURE=0.0

ENTITY_EXTRACTOR_MODEL_NAME=urchade/gliner_medium-v2
ENTITY_EXTRACTOR_THRESHOLD=0.35
EXTRACTION_ALLOWED_CHUNK_TYPES=abstract,body
EXTRACTION_ALLOWED_SECTION_TYPES=abstract,introduction,related_work,method,methods,approach,experiment,experiments,results,discussion,conclusion,future_work
KNOWLEDGE_UNIT_MAX_PER_CHUNK=8
LATENT_MIN_CLUSTER_SIZE=3
LATENT_SIMILARITY_THRESHOLD=0.72

DATA_DIR=./data
TEI_DIR=./data/tei
PDF_CACHE_DIR=./data/pdf_cache
PDF_DOWNLOAD_BASE_URL=
PDF_DOWNLOAD_TIMEOUT_SECONDS=120
LOG_DIR=./logs
```

说明：

- `SOURCE_DATABASE_URL` 指向只读源库。
- `APP_DATABASE_URL` 指向项目运行库，可以和源库相同，也可以独立。
- `APP_TABLE_PREFIX` 默认是 `literature_kb_`，所有项目运行表都会使用此前缀。
- `SOURCE_PAPER_SQL` 为空时使用字段映射自动读取 `SOURCE_PAPER_TABLE`；填写时会作为自定义源查询使用。
- `PDF_DOWNLOAD_BASE_URL` 用于源表只保存对象 key 或相对路径时拼接下载地址。
- `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`LLM_TIMEOUT_SECONDS` 和 `LLM_TEMPERATURE` 用于知识单元抽取与隐性概念命名；敏感值应只放在 `.env`。
- `ENTITY_EXTRACTOR_MODEL_NAME` 和 `ENTITY_EXTRACTOR_THRESHOLD` 控制 GLiNER 技术实体抽取。
- `EXTRACTION_ALLOWED_CHUNK_TYPES`、`EXTRACTION_ALLOWED_SECTION_TYPES` 和 `KNOWLEDGE_UNIT_MAX_PER_CHUNK` 控制实体与知识单元抽取范围。
- `LATENT_MIN_CLUSTER_SIZE` 和 `LATENT_SIMILARITY_THRESHOLD` 控制可选的隐性技术概念发现。

## MySQL 源表字段映射

源表字段通过 `.env` 映射，不要求源表字段名和项目字段一致。

| 配置项 | 项目字段 | 默认值 |
|---|---|---|
| `SOURCE_FIELD_PAPER_ID` | 源论文 ID | `id` |
| `SOURCE_FIELD_TITLE` | 标题 | `title` |
| `SOURCE_FIELD_ABSTRACT` | 摘要 | `abstract` |
| `SOURCE_FIELD_KEYWORDS` | 关键词 | `keywords` |
| `SOURCE_FIELD_AUTHORS` | 作者 | `authors` |
| `SOURCE_FIELD_INSTITUTIONS` | 机构 | `institutions` |
| `SOURCE_FIELD_YEAR` | 年份 | `year` |
| `SOURCE_FIELD_VENUE` | 期刊/会议 | `venue` |
| `SOURCE_FIELD_DOI` | DOI | `doi` |
| `SOURCE_FIELD_URL` | 论文页面或 PDF URL | `url` |
| `SOURCE_FIELD_PDF_PATH` | PDF 路径、URL 或对象 key | `pdf_path` |
| `SOURCE_FIELD_LANGUAGE` | 语言 | `language` |

同步逻辑会把源表记录写入 `literature_kb_papers`，不会创建、修改或删除源表数据。

## 推荐运行流程

以下命令默认在已激活的 `literature-kb` conda 环境中执行。

### 1. 检查服务连通性

```bash
python -B scripts/check_services.py
```

该命令检查：

- `SOURCE_DATABASE_URL`
- `APP_DATABASE_URL`
- `GROBID_BASE_URL/api/isalive`

OpenSearch 可在初始化索引时验证。

### 2. 创建项目运行表

先预览 SQL：

```bash
python -B scripts/init_app_tables.py --show-sql
```

确认无误后创建 `literature_kb_` 前缀表：

```bash
python -B scripts/init_app_tables.py --execute
```

会创建的表包括：`literature_kb_papers`、`literature_kb_parse_jobs`、`literature_kb_grobid_authors`、`literature_kb_sections`、`literature_kb_paragraphs`、`literature_kb_figures`、`literature_kb_tables`、`literature_kb_references`、`literature_kb_chunks`、`literature_kb_index_jobs`、`literature_kb_entities`、`literature_kb_entity_mentions`、`literature_kb_knowledge_units`、`literature_kb_knowledge_unit_entities`、`literature_kb_extraction_jobs`、`literature_kb_latent_tech_concepts` 和 `literature_kb_latent_concept_units`。

### 3. 同步论文元数据

先做 dry-run：

```bash
python -B scripts/sync_papers.py --limit 100 --only-with-pdf --dry-run
```

实际写入项目表：

```bash
python -B scripts/sync_papers.py --limit 100 --only-with-pdf
```

如需只录入尚未存在于 `literature_kb_papers` 的新文献：

```bash
python -B scripts/sync_papers.py --limit 100 --only-with-pdf --new-only
```

`--only-with-pdf` 会只同步存在 `pdf_path` 的记录；如需同步全部元数据，可去掉该参数。`--new-only` 会跳过本地表中已存在的 `source_paper_id`，并继续向后扫描源库直到达到 `limit` 或没有更多新记录。未使用 `--new-only` 时，同步使用 upsert 刷新已有记录，不会因为已同步过同一篇文献而唯一键冲突失败。

### 4. 调用 GROBID 解析

确保 GROBID 已启动后，解析单篇论文：

```bash
python -B scripts/parse_one.py --paper-id P-123
```

默认情况下，如果 `literature_kb_parse_jobs` 中已有该论文的成功解析记录，且对应 TEI 文件仍存在，命令会返回 `skipped`，不会重复调用 GROBID。如需强制重新解析，可加 `--force`：

```bash
python -B scripts/parse_one.py --paper-id P-123 --force
```

解析流程会从 `literature_kb_papers` 读取 PDF 信息，将 PDF 下载或复制到 `PDF_CACHE_DIR`，调用 GROBID，保存 TEI XML 到 `TEI_DIR`，并写入作者、章节、段落、图、表和参考文献表。

### 5. 构建 chunks

```bash
python -B scripts/build_chunks.py --paper-id P-123
```

chunk 类型包括 `abstract`、`body`、`figure_caption`、`table_caption` 和 `reference`。默认 OpenSearch 同步只索引适合检索的正文与说明类 chunks。

### 6. 技术实体与知识单元抽取

技术实体与知识单元抽取以 `literature_kb_chunks` 为输入，只写入 `APP_TABLE_PREFIX` 指定的项目表，不修改 MySQL 源表。推荐顺序是先建表，再完成论文同步、PDF 解析和 chunks 构建，然后执行抽取。

先确认新增项目表 SQL：

```bash
python -B scripts/init_app_tables.py --show-sql
```

确认无误后创建项目表：

```bash
python -B scripts/init_app_tables.py --execute
```

实体阶段使用 GLiNER，从 `abstract` 和 `body` chunks 中抽取技术实体，写入 `literature_kb_entities` 与 `literature_kb_entity_mentions`。知识单元阶段读取已有实体 mentions，调用 OpenAI-compatible LLM 抽取研究问题、技术方法、关键瓶颈、未来方向、结论判断等知识单元，并写入 `literature_kb_knowledge_units` 和 `literature_kb_knowledge_unit_entities`。

#### Entity Quality Filtering

After GLiNER returns candidate entities, the pipeline applies deterministic post-processing:

- filters document artifacts such as `Scheme 3` and `manuscript`
- filters bare generic terms such as `yields`, `substrate`, and `barrier`
- filters unit/value-only expressions such as `kcal/mol`
- corrects common type errors such as `DTBP -> 材料对象`
- applies per-type confidence thresholds

Raw entity mentions are still preserved as evidence-level records when accepted. The Streamlit UI shows an `Entities Summary` table for unique entities and raw mention tables for traceability.

建议先跑 dry-run 检查统计和模型配置：

```bash
python -B scripts/run_extraction_pipeline.py --limit 10 --stage entities --dry-run
python -B scripts/run_extraction_pipeline.py --limit 10 --stage units --dry-run
python -B scripts/run_extraction_pipeline.py --limit 10 --stage all --dry-run
```

确认输出合理后，去掉 `--dry-run` 才会写入项目表。`--stage entities` 只跑实体阶段，`--stage units` 只跑知识单元阶段，`--stage all` 会先跑实体再跑知识单元；`--paper-id P-123` 可限制单篇论文，`--reprocess` 可重跑已经成功记录的 chunk。

可选的隐性技术概念发现会读取 `literature_kb_knowledge_units`，使用 embedding 聚类，并对满足 `LATENT_MIN_CLUSTER_SIZE` 和跨论文支撑条件的 cluster 调用 LLM 命名，写入 `literature_kb_latent_tech_concepts` 和 `literature_kb_latent_concept_units`：

```bash
python -B scripts/run_latent_concept_discovery.py --limit 100 --dry-run
```

### 7. 初始化 OpenSearch 索引

```bash
python -B scripts/init_index.py
```

默认索引名来自 `OPENSEARCH_INDEX`，通常是 `literature_chunks_v1`。也可以临时覆盖：

```bash
python -B scripts/init_index.py --index literature_chunks_v1
```

### 8. 同步 OpenSearch

```bash
python -B scripts/sync_index.py --limit 100
```

如需重新写入已成功索引过的 chunks：

```bash
python -B scripts/sync_index.py --limit 100 --reindex
```

同步会记录到 `literature_kb_index_jobs`。

### 9. 命令行检索

```bash
python -B scripts/search_demo.py --query "quality control" --mode hybrid --top-k 5
```

可选过滤参数：

```bash
python -B scripts/search_demo.py --query "quality control" --mode keyword --top-k 5 --year-from 2020 --year-to 2024 --chunk-type body --section-type results
```

支持的 `mode`：`keyword`、`vector`、`hybrid`。

### 10. 检索 API

启动 FastAPI：

```bash
uvicorn app.main:app --reload
```

健康检查：

```bash
curl http://localhost:8000/health
```

检索 API：

```bash
curl "http://localhost:8000/api/search?q=quality%20control&mode=hybrid&top_k=5"
```

`/api/search` 支持参数：`q`、`mode`、`top_k`、`year_from`、`year_to`、`venue`、`section_type`、`chunk_type`、`paper_id`、`source_paper_id`。

文档处理流程也提供薄 API，供 Streamlit 等前端串联已有后端流程：

- `POST /api/papers/sync`：同步源 MySQL 论文元数据到 `literature_kb_papers`，请求体支持 `limit`、`only_with_pdf`、`dry_run` 和 `new_only`。
- `POST /api/parse/{paper_id}`：调用 GROBID 解析单篇论文，请求体可传 `{"force": true}` 强制重新解析。
- `POST /api/chunks/{paper_id}/build`：为已解析论文构建 evidence chunks。
- `POST /api/index/init`：初始化 OpenSearch chunks 索引，请求体可传 `{"index": "literature_chunks_v1"}`。
- `POST /api/index/sync`：同步 chunks 到 OpenSearch，请求体支持 `limit`、`reindex` 和 `index`。

### 11. Streamlit 界面

```bash
streamlit run ui/streamlit_app.py
```

默认 UI 会请求 `http://localhost:8000`。如果 FastAPI 不在默认地址，打开 Streamlit 后在侧栏修改 API URL。

Streamlit 包含两个页签：`Search` 用于检索，`Parse Documents` 用于串联文档处理流程。`Parse Documents` 页面只调用 FastAPI，不包含核心解析逻辑；它可以依次触发论文同步、单篇 PDF 解析、chunks 构建、OpenSearch 索引初始化和索引同步，并展示每一步返回的 JSON 状态。同步表单默认启用 `Only new`，避免反复 upsert 已同步的源记录；取消该选项可刷新已有论文元数据。

## 检索结果字段

检索结果统一返回：

- `chunk_id`、`paper_id`、`source_paper_id`
- `title`、`authors`、`year`、`venue`
- `section_title`、`section_type`、`chunk_type`
- `page_start`、`page_end`
- `text`、`score`
- `doi`、`url`、`pdf_path`

hybrid 检索使用 RRF 融合 keyword 和 vector 结果；单侧失败时会尽量降级返回另一侧结果，并在 `degraded` 和 `errors` 中说明。

## 常见问题

### 为什么不直接修改源表？

第一阶段约束是不修改源表。项目只从源表读取元数据，把标准化结果写入 `APP_TABLE_PREFIX` 指定的项目表，便于回滚、重建和排查。

### 为什么需要 `literature_kb_papers`？

它是项目运行表，用于保存源表字段映射后的稳定快照、项目内部 `paper_id`、PDF 状态和同步时间。解析、chunk、索引流程都依赖这个稳定入口，避免后续流程直接耦合源表结构。

### PDF 下载失败怎么办？

优先确认 `SOURCE_FIELD_PDF_PATH` 或 `SOURCE_FIELD_URL` 是否能得到真实 PDF 地址。本项目会尝试本地文件、缓存文件、URL、ACS PDF URL 后缀和 `PDF_DOWNLOAD_BASE_URL` 拼接对象 key。需要登录、Cookie 或机构代理的下载场景，建议先手动下载 PDF 放入 `DATA_DIR` 或 `PDF_CACHE_DIR`。

### GROBID 无法连接怎么办？

先确认 GROBID 服务已启动，再访问 `GROBID_BASE_URL/api/isalive`。也可以运行：

```bash
python -B scripts/check_services.py
```

### OpenSearch 没有结果怎么办？

按顺序确认：已创建索引、已构建 chunks、已同步索引、查询的 `chunk_type` 或 `section_type` 过滤条件没有过窄。

```bash
python -B scripts/init_index.py
python -B scripts/sync_index.py --limit 100 --reindex
```

### vector 或 hybrid 第一次检索很慢怎么办？

第一次会加载 `EMBEDDING_MODEL_NAME` 对应的 sentence-transformers 模型，CPU 环境下会更慢。模型加载完成后，同一进程内后续请求会更快。

## 测试

运行完整测试：

```bash
python -B -m unittest discover -s tests -p "test_*.py" -v
```

在 conda 环境中运行 pytest：

```bash
conda run -n literature-kb python -B -m pytest tests -v
```
