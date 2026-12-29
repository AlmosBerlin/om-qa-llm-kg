"""
Batch knowledge ingestion script.
Processes all documents in data/raw except 格力系维修手册 and 格力系维修手册2.
"""
import os
import sys
import traceback
import json
from dotenv import load_dotenv

# Force unbuffered output for real-time progress tracking
sys.stdout.reconfigure(line_buffering=True)  # type: ignore
sys.stderr.reconfigure(line_buffering=True)  # type: ignore

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app.services.parser import extract_text
from app.services.extractor import extract_entities_and_relations
from app.services.graph import Neo4jOps

# Paths
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")

# Files to exclude
EXCLUDE = ["格力系维修手册.pdf", "格力系维修手册2.pdf"]

# Supported extensions
EXTENSIONS = ('.pdf', '.docx')


def get_files_to_process():
    files = []
    for fname in sorted(os.listdir(RAW_DIR)):
        if fname in EXCLUDE:
            print(f"[SKIP] 排除文件: {fname}")
            continue
        if fname.lower().endswith(EXTENSIONS):
            files.append(fname)
        else:
            print(f"[SKIP] 不支持的格式: {fname}")
    return files


def process_file(fname: str):
    file_path = os.path.join(RAW_DIR, fname)
    print(f"\n{'='*60}")
    print(f"[START] 开始处理: {fname}")
    print(f"[INFO] 文件大小: {os.path.getsize(file_path) / 1024 / 1024:.2f} MB")

    # Step 1: Extract text
    print("[STEP 1/3] 提取文本...")
    try:
        text = extract_text(file_path)
        print(f"[INFO] 提取文本长度: {len(text)} 字符")
    except Exception as e:
        print(f"[ERROR] 文本提取失败: {e}")
        traceback.print_exc()
        return None

    # Step 2: LLM extraction
    print("[STEP 2/3] LLM 实体关系抽取...")
    try:
        extraction = extract_entities_and_relations(text)
        print(f"[INFO] 抽取到 {len(extraction.get('entities', []))} 个实体, "
              f"{len(extraction.get('relations', []))} 个关系")
    except Exception as e:
        print(f"[ERROR] 信息抽取失败: {e}")
        traceback.print_exc()
        return None

    # Step 3: Store in Neo4j
    print("[STEP 3/3] 存入 Neo4j 知识图谱...")
    try:
        graph = Neo4jOps()
        graph.create_from_extraction(extraction)
        graph.close()
        print("[DONE] 知识入库成功")
    except Exception as e:
        print(f"[ERROR] 图谱构建失败: {e}")
        traceback.print_exc()
        return None

    return extraction


def main():
    files = get_files_to_process()
    print(f"\n共 {len(files)} 个文件待处理:")
    for i, f in enumerate(files, 1):
        print(f"  {i}. {f}")

    results = {}
    for idx, fname in enumerate(files, 1):
        print(f"\n{'#'*60}")
        print(f"# 进度: {idx}/{len(files)}")
        print(f"{'#'*60}")
        extraction = process_file(fname)
        results[fname] = "success" if extraction is not None else "failed"

    print("\n" + "="*60)
    print("批量入库完成！汇总:")
    for fname, status in results.items():
        print(f"  [{status.upper()}] {fname}")

    success_count = sum(1 for v in results.values() if v == "success")
    print(f"\n成功: {success_count}/{len(results)}")


if __name__ == "__main__":
    main()
