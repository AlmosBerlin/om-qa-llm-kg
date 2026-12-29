"""准确率评估指标计算模块"""

from typing import List, Dict, Any


def exact_match_accuracy(predictions: List[str], ground_truth: List[str]) -> float:
    """精确匹配准确率"""
    if not ground_truth:
        return 1.0 if not predictions else 0.0
    correct = sum(1 for p, g in zip(predictions, ground_truth) if p == g)
    return correct / len(ground_truth)


def keyword_recall(predicted: List[str], expected_keywords: List[str]) -> float:
    """
    召回率：预期的关键词中有多少出现在预测结果中。
    对每个 expected keyword，检查是否出现在任意 predicted 项中。
    """
    if not expected_keywords:
        return 1.0 if not predicted else 0.0
    found = 0
    for kw in expected_keywords:
        for pred in predicted:
            if kw.lower() in pred.lower():
                found += 1
                break
    return found / len(expected_keywords)


def keyword_precision(predicted: List[str], expected_keywords: List[str]) -> float:
    """
    精确率：预测结果中有多少项包含至少一个预期关键词。
    """
    if not predicted:
        return 1.0 if not expected_keywords else 0.0
    relevant = 0
    for pred in predicted:
        for kw in expected_keywords:
            if kw.lower() in pred.lower():
                relevant += 1
                break
    return relevant / len(predicted)


def f1_score(precision: float, recall: float) -> float:
    """计算 F1 分数"""
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def fault_name_match(predicted: str, ground_truth: str) -> bool:
    """故障名称匹配：精确匹配 或 包含匹配"""
    if not predicted or not ground_truth:
        return predicted == ground_truth
    p = predicted.lower().strip()
    g = ground_truth.lower().strip()
    return p == g or g in p or p in g


def _flatten_causes(result: Dict[str, Any]) -> list:
    """兼容新旧格式：causes 可能是 [str] 或 [{cause, solutions}]。"""
    raw = result.get("causes", [])
    if not raw:
        return []
    if isinstance(raw[0], str):
        return raw
    return [c["cause"] if isinstance(c, dict) else c for c in raw]


def _flatten_solutions(result: Dict[str, Any]) -> list:
    """兼容新旧格式：solutions 可能是 [str] 或从 causes[].solutions 提取。"""
    raw = result.get("solutions", [])
    if raw and isinstance(raw[0], str):
        return raw
    # 从 causes 中提取
    sols = []
    for c in result.get("causes", []):
        if isinstance(c, dict):
            for s in c.get("solutions", []):
                sols.append(s)
    return sols


def evaluate_case(result: Dict[str, Any], expected: Dict[str, Any]) -> Dict[str, Any]:
    """
    评估单个测试用例。
    result: 系统返回的格式 {"question", "causes", "solutions", "fault_name"}
    expected: 预期格式 {"question", "expected_fault", "expected_causes", "expected_solutions"}
    """
    fault_ok = fault_name_match(
        result.get("fault_name") or "",
        expected.get("expected_fault", "")
    )

    predicted_causes = _flatten_causes(result)
    predicted_solutions = _flatten_solutions(result)

    cause_recall = keyword_recall(
        predicted_causes,
        expected.get("expected_causes", [])
    )
    cause_precision = keyword_precision(
        predicted_causes,
        expected.get("expected_causes", [])
    )
    cause_f1 = f1_score(cause_precision, cause_recall)

    solution_recall = keyword_recall(
        predicted_solutions,
        expected.get("expected_solutions", [])
    )
    solution_precision = keyword_precision(
        predicted_solutions,
        expected.get("expected_solutions", [])
    )
    solution_f1 = f1_score(solution_precision, solution_recall)

    return {
        "question": expected["question"],
        "fault_ok": fault_ok,
        "fault_predicted": result.get("fault_name"),
        "fault_expected": expected.get("expected_fault"),
        "cause_recall": cause_recall,
        "cause_precision": cause_precision,
        "cause_f1": cause_f1,
        "solution_recall": solution_recall,
        "solution_precision": solution_precision,
        "solution_f1": solution_f1,
        "causes_returned": predicted_causes,
        "causes_expected": expected.get("expected_causes", []),
        "solutions_returned": predicted_solutions,
        "solutions_expected": expected.get("expected_solutions", []),
    }


def generate_report(results: List[Dict]) -> str:
    """生成评估报告"""
    total = len(results)
    fault_correct = sum(1 for r in results if r["fault_ok"])
    fault_acc = fault_correct / total if total > 0 else 0.0

    avg_cause_recall = sum(r["cause_recall"] for r in results) / total if total else 0
    avg_cause_precision = sum(r["cause_precision"] for r in results) / total if total else 0
    avg_cause_f1 = sum(r["cause_f1"] for r in results) / total if total else 0
    avg_solution_recall = sum(r["solution_recall"] for r in results) / total if total else 0
    avg_solution_precision = sum(r["solution_precision"] for r in results) / total if total else 0
    avg_solution_f1 = sum(r["solution_f1"] for r in results) / total if total else 0

    lines = []
    lines.append("=" * 70)
    lines.append("                 知识图谱运维系统 - 准确率测试报告")
    lines.append("=" * 70)
    lines.append(f"  测试用例总数: {total}")
    lines.append(f"  故障识别准确率: {fault_acc:.1%} ({fault_correct}/{total})")
    lines.append("")
    lines.append("-" * 70)
    lines.append("  指标              | 召回率  | 精确率  | F1     ")
    lines.append("-" * 70)
    lines.append(f"  可能原因 (Cause)   | {avg_cause_recall:6.1%} | {avg_cause_precision:6.1%} | {avg_cause_f1:6.3f}")
    lines.append(f"  处理方式 (Solution)| {avg_solution_recall:6.1%} | {avg_solution_precision:6.1%} | {avg_solution_f1:6.3f}")
    lines.append("-" * 70)
    lines.append("")

    # 每用例详情
    for i, r in enumerate(results, 1):
        status = "PASS" if r["fault_ok"] and r["cause_f1"] >= 0.3 else "FAIL"
        lines.append(f"[{status}] 用例{i}: {r['question']}")
        ok = "OK" if r["fault_ok"] else "FAIL"
        lines.append(f"  故障识别: 预测='{r['fault_predicted']}' 期望='{r['fault_expected']}' [{ok}]")
        lines.append(f"  原因: 预测={r['causes_returned']}")
        lines.append(f"        期望关键词={r['causes_expected']}")
        lines.append(f"        Recall={r['cause_recall']:.1%} Precision={r['cause_precision']:.1%} F1={r['cause_f1']:.3f}")
        lines.append(f"  处理: 预测={r['solutions_returned'][:3]}{'...' if len(r['solutions_returned']) > 3 else ''}")
        lines.append(f"        期望关键词={r['solutions_expected']}")
        lines.append(f"        Recall={r['solution_recall']:.1%} Precision={r['solution_precision']:.1%} F1={r['solution_f1']:.3f}")
        lines.append("")

    # 综合评分
    overall = (fault_acc * 0.4 + avg_cause_f1 * 0.3 + avg_solution_f1 * 0.3)
    lines.append("=" * 70)
    lines.append(f"  综合评分 (加权): {overall:.1%}")
    lines.append(f"  故障识别 40% + 原因F1 30% + 处理方式F1 30%")
    lines.append("=" * 70)

    return "\n".join(lines)
