# 基于 LLM 与知识图谱的智能设备运维问答系统

**把多源异构的设备手册变成可查询的知识图谱，并用可追溯的路径回答运维问题。**

厦门大学 · 软件工程 · 项目展示（2026）

[English](README.md)

---

## 项目背景

设备运维知识分散在手册、故障报告、维修工单里。关键词检索只能返回整页文档，无法直接给出答案；同一个故障代码在不同品牌下含义还可能不同，"故障现象 → 故障原因 → 处理方式"的关联仍需人工串联。

本项目实现了一个问答系统：

- 解析 Word / PDF 文档，用 LLM 抽取实体与关系；
- 写入 Neo4j 知识图谱，支持新增文档增量更新；
- 通过显式图路径（故障 → 原因 → 处理方式）检索答案，结果可追溯到证据，而非黑盒段落；
- 用 Redis 管理多轮会话状态。

## 核心结果

| 指标 | 结果 |
|---|---|
| 抽取结果解析成功率（四层 JSON 修复） | 约 70% → **95% 以上** |
| 知识图谱规模 | **4,087** 个节点 · **3,643** 条关系 |
| 图谱模式 | **6** 类实体 · **6** 类关系 |
| 语料规模 | **12** 份技术文档（约 **1,800** 页）· 覆盖 **20+** 品牌 |
| 跨品牌消歧 | **227** 条映射覆盖 **162** 个故障代码 |
| 故障识别准确率 | **100%**（25 条测试集） |
| 原因 / 处理方式 F1 | **0.644** / **0.863** |
| 综合得分 | **85.2%**（初始版 53.1%） |
| 原因 / 处理方式召回率 | 24.1% → **81.3%** / 35.9% → **91.6%** |
| 响应时间 | 90–180 秒 → **2–5 秒**（生成模型由 DeepSeek-R1-14B 换为 Qwen2.5-3B） |

## 系统架构

```
Word / PDF 文档
        │  pdfplumber · python-docx
        ▼
文档解析与分块
        │  jieba 中文分词
        ▼
基于 LLM 的知识抽取  （DeepSeek API / 本地 Ollama）
        │  结构化 JSON + 四层 JSON 修复
        ▼
实体与关系链接
        │  品牌识别 → 故障代码映射
        │  → 关键词 / LLM 语义匹配 → 评分兜底
        ▼
Neo4j 知识图谱（4,087 节点 / 3,643 关系）
        │  Cypher 查询（故障 → 原因 → 处理方式 可追溯）
        ▼
答案生成 + Redis 多轮会话
        ▼
FastAPI + Uvicorn Web API / 界面（上传与图谱增量更新）
```

## 工作流程

1. **文档解析**：解析 Word / PDF 手册，切分为文本块。
2. **知识抽取**：LLM 抽取实体与关系输出 JSON；四层 JSON 修复策略将解析成功率由约 70% 提升至 95% 以上。
3. **实体链接**：四级策略（品牌识别 → 故障代码映射 → 关键词 / LLM 语义匹配 → 评分兜底）解决命名歧义，含 227 条跨品牌映射、覆盖 162 个故障代码。
4. **图谱构建**：写入 Neo4j，支持新文档增量更新。
5. **智能问答**：问题链接到图谱节点，经 Cypher 路径（故障 → 原因 → 处理方式）检索，再生成自然语言答案；多轮上下文存于 Redis。

## 评估说明

在自建的 25 条测试集上评估：故障识别准确率 100%、原因 F1 0.644、处理方式 F1 0.863、综合得分 85.2%（初始版 53.1%）。生成模型由 DeepSeek-R1-14B 换为 Qwen2.5-3B 后，响应时间由 90–180 秒降至 2–5 秒；原因召回率由 24.1% 升至 81.3%、处理方式召回率由 35.9% 升至 91.6%。

> 以上数据来自在小型自建测试集上的评估，描述的是该原型系统的表现，不代表生产环境基准。

## 技术栈

Python · FastAPI · Uvicorn · Neo4j（Cypher）· Redis · DeepSeek API · Ollama（Qwen2.5-3B）· pdfplumber · python-docx · jieba · Docker

## 目录结构

| 路径 | 内容 |
|---|---|
| `backend/app/` | FastAPI 应用：路由（`upload`、`query`、`chat`）与服务（`parser`、`extractor`、`graph`、`qa`、`llm_answer`、`chat_history`） |
| `backend/static/index.html` | 单页前端，挂在根路径 `/` |
| `backend/batch_ingest.py` | 批量入库脚本：解析 → 抽取 → 写入 Neo4j |
| `backend/fault_names.txt` | 实体链接使用的标准故障名称表 |
| `backend/tests/` | 评测脚本（`test_runner.py`）、25 条测试集（`test_data.py`）、指标（`metrics.py`） |
| `docs/eval_report.txt` | 最终版 25 条评测的完整输出 |
| `data/raw/` | 放入你自己的 Word / PDF 手册（仓库不附带，见 `data/README.md`） |

## 本地运行

前置：Python 3.10+、Neo4j（`bolt://localhost:7687`）、Redis，以及 DeepSeek API Key 或本地 Ollama 模型。

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env      # 填入 NEO4J_* / REDIS_URL / DEEPSEEK_API_KEY
python -m uvicorn app.main:app --reload --port 8000
```

浏览器打开 http://localhost:8000 即为前端页面。用你自己的手册构建图谱：

```bash
python backend/batch_ingest.py          # 读取 data/raw/*.pdf 与 *.docx，说明见 data/README.md
cd backend && python -m tests.test_runner   # 可选：重跑 25 条评测
```

`.env` 已被 `.gitignore` 忽略，仓库里只保留 `.env.example`，不含任何凭据。

## 仓库状态

本仓库包含一个独立设计与实现的 LLM + 知识图谱系统的完整源码（2025 年 12 月 – 2026 年 4 月）。评测所用的第三方设备手册受版权保护，不随仓库分发。
