# Equipment O&M Question-Answering System with LLM + Knowledge Graph

**An end-to-end LLM application that turns heterogeneous equipment manuals into a queryable knowledge graph, and answers maintenance questions with traceable evidence.**

Project showcase · Xiamen University · Software Engineering · 2026

[中文说明](README.zh-CN.md)

---

## Why this project

Equipment O&M knowledge is scattered across manuals, fault reports and repair tickets. Keyword search over these documents returns pages, not answers: the same fault code can mean different things across brands, and a technician still has to connect "symptom → cause → handling method" by hand.

This project builds a question-answering system that:

- parses Word / PDF documents and extracts entities and relations with an LLM;
- stores them in a Neo4j knowledge graph and supports incremental graph updates;
- retrieves answers through explicit graph paths (fault → cause → solution), so every answer is traceable to evidence rather than a black-box paragraph;
- handles multi-turn conversations with Redis-managed session state.

## Key results

| Metric | Result |
|---|---|
| Extraction parse success (4-layer JSON repair) | ~70% → **>95%** |
| Knowledge graph scale | **4,087** nodes · **3,643** relationships |
| Schema | **6** entity types · **6** relation types |
| Corpus | **12** technical documents (~**1,800** pages) · **20+** brands |
| Cross-brand disambiguation | **227** mappings covering **162** fault codes |
| Fault identification accuracy | **100%** (25-case test set) |
| Cause / solution F1 | **0.644** / **0.863** |
| Overall score | **85.2%** (baseline 53.1%) |
| Cause / solution recall | 24.1% → **81.3%** / 35.9% → **91.6%** |
| Response time | 90–180 s → **2–5 s** (generation model switched from DeepSeek-R1-14B to Qwen2.5-3B) |

## Architecture

```
Word / PDF documents
        │  pdfplumber · python-docx
        ▼
Document parsing & chunking
        │  jieba (Chinese segmentation)
        ▼
LLM-based knowledge extraction  (DeepSeek API / local Ollama)
        │  structured JSON + 4-layer JSON repair
        ▼
Entity & relation linking
        │  brand detection → fault-code mapping
        │  → keyword / LLM semantic matching → scoring fallback
        ▼
Neo4j knowledge graph  (4,087 nodes / 3,643 relations)
        │  Cypher queries (traceable fault → cause → solution)
        ▼
Answer generation + Redis-managed multi-turn session
        ▼
FastAPI + Uvicorn Web API / UI  (upload & incremental graph update)
```

## How it works

1. **Document parsing** — Word / PDF manuals are parsed into text blocks and chunked for extraction.
2. **Knowledge extraction** — an LLM extracts entities and relations as JSON; a four-layer JSON repair strategy recovers malformed output and raises parse success from ~70% to over 95%.
3. **Entity linking** — a four-stage strategy (brand detection → fault-code mapping → keyword / LLM semantic matching → scoring fallback) resolves naming ambiguity, including 227 cross-brand mappings for 162 fault codes.
4. **Graph construction** — entities and relations are written to Neo4j; new documents can be added incrementally.
5. **Question answering** — questions are linked to graph nodes, answered via Cypher paths (fault → cause → handling method), and generated into natural-language responses with multi-turn context in Redis.

## Evaluation

Evaluated on a self-built 25-case test set: 100% fault identification accuracy, cause F1 0.644, solution F1 0.863, overall 85.2% (vs. 53.1% baseline). Switching the answer-generation model from DeepSeek-R1-14B to Qwen2.5-3B cut response time from 90–180 s to 2–5 s. Cause recall rose from 24.1% to 81.3% and solution recall from 35.9% to 91.6%.

> Note: these numbers come from evaluation on a small, self-built test set and describe this prototype, not a production benchmark.

## Tech stack

Python · FastAPI · Uvicorn · Neo4j (Cypher) · Redis · DeepSeek API · Ollama (Qwen2.5-3B) · pdfplumber · python-docx · jieba · Docker

## Repository layout

| Path | What it is |
|---|---|
| `backend/app/` | FastAPI app — routers (`upload`, `query`, `chat`), services (`parser`, `extractor`, `graph`, `qa`, `llm_answer`, `chat_history`) |
| `backend/static/index.html` | Single-page front end served at `/` |
| `backend/batch_ingest.py` | Batch pipeline: parse → extract → load Neo4j |
| `backend/fault_names.txt` | Canonical fault-name list used by entity linking |
| `backend/tests/` | Evaluation harness (`test_runner.py`), 25-case test set (`test_data.py`), metrics (`metrics.py`) |
| `docs/eval_report.txt` | Full output of the final 25-case evaluation |
| `data/raw/` | Put your own Word / PDF manuals here (not included — see `data/README.md`) |

## Run locally

Prerequisites: Python 3.10+, Neo4j (running on `bolt://localhost:7687`), Redis, and either a DeepSeek API key or a local Ollama model.

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env      # fill in NEO4J_* / REDIS_URL / DEEPSEEK_API_KEY
python -m uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000 for the web UI. To build the graph from your own manuals:

```bash
python backend/batch_ingest.py          # reads data/raw/*.pdf and *.docx, see data/README.md
cd backend && python -m tests.test_runner   # optional: re-run the 25-case evaluation
```

`.env` is git-ignored; only `.env.example` is tracked. No credentials are stored in this repository.

## Repository status

This repository contains the source of an independent LLM + knowledge graph system I designed and built (December 2025 – April 2026). The third-party equipment manuals used in the evaluation are copyrighted and are not redistributed here.
