#!/usr/bin/env python
"""自动化准确率测试脚本

用法:
    cd backend
    python -m tests.test_runner                # 仅运行已有知识库的问答测试
    python -m tests.test_runner --upload        # 上传文档后运行完整测试
    python -m tests.test_runner --api           # 通过HTTP API测试(需先启动服务)
    python -m tests.test_runner --output report.txt  # 输出报告到文件
"""

import sys
import os
import time
import json
import argparse
from datetime import datetime

# 确保 backend 目录在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_data import get_test_queries, get_test_summary
from tests.metrics import evaluate_case, generate_report


def check_neo4j():
    """检查 Neo4j 连接状态"""
    try:
        from app.services.graph import Neo4jOps
        g = Neo4jOps()
        with g.driver.session() as session:
            result = session.run("RETURN 1 as n")
            result.single()
        g.close()
        return True, "Neo4j 连接正常"
    except Exception as e:
        return False, f"Neo4j 连接失败: {e}"


def get_graph_stats():
    """获取图谱统计信息"""
    try:
        from app.services.graph import Neo4jOps
        g = Neo4jOps()
        stats = {}
        with g.driver.session() as session:
            for label in ["故障现象", "故障原因", "处理方式", "故障代码", "设备", "部件"]:
                result = session.run(f"MATCH (n:{label}) RETURN count(n) as c")
                stats[label] = result.single()["c"]
        g.close()
        return stats
    except Exception as e:
        return {"error": str(e)}


def run_query_direct(question: str) -> dict:
    """直接调用 qa 模块（绕过 HTTP）"""
    from app.services.qa import handle_query
    return handle_query(question)


def run_query_api(question: str, base_url: str = "http://localhost:8000") -> dict:
    """通过 HTTP API 调用问答"""
    import urllib.request
    import urllib.error

    url = f"{base_url}/query/"
    data = json.dumps({"question": question}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        return {"question": question, "causes": [f"API请求失败: {e}"], "solutions": [], "fault_name": None}
    except Exception as e:
        return {"question": question, "causes": [f"错误: {e}"], "solutions": [], "fault_name": None}


def run_all_tests(use_api: bool = False, base_url: str = "http://localhost:8000") -> dict:
    """运行所有测试用例"""
    test_cases = get_test_queries()
    results = []

    print(f"\n{'='*60}")
    print(f"  开始测试: {len(test_cases)} 个用例")
    print(f"  模式: {'HTTP API' if use_api else '直接调用'}")
    print(f"{'='*60}\n")

    for i, case in enumerate(test_cases, 1):
        question = case["question"]
        print(f"[{i}/{len(test_cases)}] 问题: {question}")

        start = time.time()
        if use_api:
            result = run_query_api(question, base_url)
        else:
            result = run_query_direct(question)
        elapsed = time.time() - start

        eval_result = evaluate_case(result, case)
        eval_result["elapsed"] = f"{elapsed:.1f}s"

        status = "PASS" if eval_result["fault_ok"] else "FAIL"
        print(f"  [{status}] 识别: '{eval_result['fault_predicted']}' "
              f"-> 期望: '{eval_result['fault_expected']}' "
              f"({elapsed:.1f}s)")
        if eval_result["causes_returned"]:
            print(f"  原因: {eval_result['causes_returned'][:3]}...")
        if eval_result["solutions_returned"]:
            print(f"  处理: {eval_result['solutions_returned'][:2]}...")
        print()

        results.append(eval_result)

    return {
        "results": results,
        "summary": get_test_summary(),
        "timestamp": datetime.now().isoformat(),
    }


def upload_documents(data_dir: str = None):
    """上传 data/raw 目录下的文档到图谱"""
    if data_dir is None:
        data_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "data", "raw"
        )

    from app.services.parser import extract_text
    from app.services.extractor import extract_entities_and_relations
    from app.services.graph import Neo4jOps

    supported = ('.pdf', '.docx')
    files = [f for f in os.listdir(data_dir) if f.lower().endswith(supported)]
    files.sort()

    if not files:
        print("没有找到可处理的文档 (.pdf, .docx)")
        return

    print(f"发现 {len(files)} 个文档待处理\n")

    for i, fname in enumerate(files, 1):
        fpath = os.path.join(data_dir, fname)
        fsize = os.path.getsize(fpath) / 1024
        print(f"[{i}/{len(files)}] {fname} ({fsize:.0f}KB)")

        try:
            text = extract_text(fpath)
            print(f"  文本提取: {len(text)} 字符")

            extraction = extract_entities_and_relations(text)
            n_entities = len(extraction.get("entities", []))
            n_relations = len(extraction.get("relations", []))
            print(f"  抽取结果: {n_entities} 实体, {n_relations} 关系")

            graph = Neo4jOps()
            graph.create_from_extraction(extraction)
            graph.close()
            print(f"  [OK] 已存入 Neo4j\n")
        except Exception as e:
            print(f"  [FAIL] 失败: {e}\n")
            continue

    print("文档上传完成\n")


def main():
    parser = argparse.ArgumentParser(description="空调维修知识图谱 - 准确率测试")
    parser.add_argument("--upload", action="store_true", help="先上传文档再测试")
    parser.add_argument("--data-dir", type=str, default=None, help="文档目录路径")
    parser.add_argument("--api", action="store_true", help="通过HTTP API测试(需先启动FastAPI服务)")
    parser.add_argument("--base-url", type=str, default="http://localhost:8000", help="API基础URL")
    parser.add_argument("--output", "-o", type=str, default=None, help="将报告保存到文件")
    parser.add_argument("--json-output", type=str, default=None, help="将详细结果保存为JSON")
    args = parser.parse_args()

    print()
    print("=" * 60)
    print("  智能设备运维管理系统 - 准确率自动化测试")
    print("=" * 60)

    # 1. 检查 Neo4j
    print("\n[1/3] 检查 Neo4j 连接...")
    ok, msg = check_neo4j()
    print(f"  {'[OK]' if ok else '[FAIL]'} {msg}")
    if not ok:
        print("\n请先启动 Neo4j 数据库后重试。")
        sys.exit(1)

    # 2. 图谱统计
    print("\n[2/3] 知识图谱当前状态:")
    stats = get_graph_stats()
    for label, count in stats.items():
        print(f"  {label}: {count} 个节点")

    total_nodes = sum(v for v in stats.values() if isinstance(v, int))
    if total_nodes == 0:
        print("\n  [WARN] 图谱为空！请先上传文档: python -m tests.test_runner --upload")
        if not args.upload:
            print("  或者使用 --upload 参数自动上传")

    # 3. 上传文档(可选)
    if args.upload:
        print(f"\n[3/3] 上传文档...")
        upload_documents(args.data_dir)
        print("上传后图谱状态:")
        stats = get_graph_stats()
        for label, count in stats.items():
            print(f"  {label}: {count} 个节点")
    else:
        print()

    # 4. 运行测试
    print("\n" + "-" * 60)
    test_result = run_all_tests(use_api=args.api, base_url=args.base_url)

    # 5. 生成报告
    report = generate_report(test_result["results"])
    print(report)

    # 6. 保存报告
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"报告已保存到: {args.output}")

    if args.json_output:
        with open(args.json_output, "w", encoding="utf-8") as f:
            json.dump(test_result, f, ensure_ascii=False, indent=2)
        print(f"详细结果已保存到: {args.json_output}")

    return test_result


if __name__ == "__main__":
    main()
