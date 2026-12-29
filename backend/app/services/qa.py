# backend/app/services/qa.py
import json
import re
import requests
import jieba
from typing import List, Optional, Dict
from .graph import Neo4jOps

# 配置 Ollama
OLLAMA_BASE_URL = "http://localhost:11434/v1"
MODEL_NAME = "deepseek-r1:14b"

# 缓存
_FAULT_KEYWORDS = None
_ERROR_CODE_MAP = None       # {code: best_fault_name}
_ALL_CODE_FAULTS = None      # {code: [fault_names...]}  所有映射

# 品牌关键词
BRAND_KEYWORDS = {
    "格力": ["格力", "gree"],
    "美的": ["美的", "midea"],
    "大金": ["大金", "daikin", "VRV"],
    "海尔": ["海尔", "haier"],
}

def load_fault_keywords() -> List[str]:
    """Load only well-connected faults (at least 1 cause with 1 solution)."""
    global _FAULT_KEYWORDS
    if _FAULT_KEYWORDS is not None:
        return _FAULT_KEYWORDS
    graph = Neo4jOps()
    try:
        with graph.driver.session() as session:
            result = session.run("""
                MATCH (f:故障现象)-[:HAS_CAUSE]->(c:故障原因)-[:HAS_SOLUTION]->(s:处理方式)
                WITH f, count(DISTINCT c) as cause_cnt
                WHERE cause_cnt >= 2
                RETURN f.name AS name
                ORDER BY cause_cnt DESC
            """)
            names = [record["name"] for record in result]
            print(f"[DEBUG] 从 Neo4j 加载故障关键词({len(names)}个): {names[:30]}...")
            _FAULT_KEYWORDS = names
            return names
    finally:
        graph.close()

def load_error_code_mapping(brand: str = None) -> Dict[str, str]:
    """
    加载错误代码→故障名映射。
    品牌筛选通过故障现象节点的 brand 属性实现：
    (f:故障现象 {brand: '格力'})-[:HAS_ERROR_CODE]->(e:故障代码 {code: 'E1'})
    """
    global _ERROR_CODE_MAP, _ALL_CODE_FAULTS
    if brand is None and _ERROR_CODE_MAP is not None:
        return _ERROR_CODE_MAP

    graph = Neo4jOps()
    try:
        with graph.driver.session() as session:
            if brand:
                result = session.run("""
                    MATCH (f:故障现象)-[:HAS_ERROR_CODE]->(e:故障代码)
                    WHERE f.brand = $brand
                    OPTIONAL MATCH (f)-[:HAS_CAUSE]->(c:故障原因)
                    WITH e.code AS code, f.name AS fault_name, count(DISTINCT c) AS cause_cnt
                    ORDER BY code, cause_cnt DESC
                    RETURN code, collect(fault_name)[0] AS best_fault
                """, brand=brand)
            else:
                result = session.run("""
                    MATCH (f:故障现象)-[:HAS_ERROR_CODE]->(e:故障代码)
                    OPTIONAL MATCH (f)-[:HAS_CAUSE]->(c:故障原因)
                    WITH e.code AS code, f.name AS fault_name, count(DISTINCT c) AS cause_cnt
                    ORDER BY code, cause_cnt DESC
                    RETURN code, collect(fault_name)[0] AS best_fault, collect(fault_name) AS all_faults
                """)

            mapping = {}
            all_faults = {}
            for record in result:
                mapping[record["code"]] = record["best_fault"]
                if not brand:
                    all_faults[record["code"]] = record.get("all_faults", [record["best_fault"]])

            if brand:
                print(f"[DEBUG] 品牌'{brand}'代码映射({len(mapping)}条)")
            else:
                print(f"[DEBUG] 通用代码映射({len(mapping)}条)")
                _ERROR_CODE_MAP = mapping
                _ALL_CODE_FAULTS = all_faults
            return mapping
    finally:
        graph.close()


def extract_brand(question: str) -> Optional[str]:
    """从问题中提取品牌名称。"""
    q_lower = question.lower()
    for brand, keywords in BRAND_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in q_lower:
                print(f"[DEBUG] 检测到品牌: {brand} (关键词: {kw})")
                return brand
    return None

def extract_fault_name_with_llm(question: str, keywords: List[str]) -> Optional[str]:
    if not keywords:
        print("[DEBUG] extract_fault_name_with_llm: 关键词列表为空")
        return None
    keywords_str = "、".join(keywords)
    prompt = f"""
你是一个空调维修领域的实体链接专家。请从用户问题中识别出故障现象的名称，并从以下列表中选择最匹配的一个。只输出选择的名称，不要输出任何其他内容。

故障名称列表：{keywords_str}

用户问题：{question}

选择（只输出名称）：
"""
    headers = {"Content-Type": "application/json"}
    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": "你是一个专业的故障实体提取助手。请严格从给定列表中选择故障名称，只输出名称。"},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0,
        "max_tokens": 999,
        "top_p": 0.9
    }
    try:
        print(f"[DEBUG] 正在请求 LLM，问题: {question}, 关键词数量: {len(keywords)}")
        response = requests.post(f"{OLLAMA_BASE_URL}/chat/completions", json=payload, headers=headers, timeout=90)
        print(f"[DEBUG] 响应状态码: {response.status_code}")
        if response.status_code == 200:
            data = response.json()
            content = data["choices"][0]["message"].get("content", "").strip()
            print(f"[DEBUG] LLM 原始返回: {content}")
            if content:
                candidate = re.sub(r'[^\u4e00-\u9fa5]', '', content)
                if not candidate:
                    candidate = content
                print(f"[DEBUG] 候选词: {candidate}")
                for kw in keywords:
                    if kw == candidate:
                        print(f"[DEBUG] 精确匹配成功: {kw}")
                        return kw
                for kw in keywords:
                    if candidate in kw or kw in candidate:
                        print(f"[DEBUG] 包含匹配成功: {kw}")
                        return kw
                print(f"[DEBUG] 候选词 '{candidate}' 不在关键词列表中")
            else:
                print("[DEBUG] LLM 返回内容为空")
        else:
            print(f"[DEBUG] LLM 请求失败，状态码: {response.status_code}")
    except Exception as e:
        print(f"[DEBUG] LLM 调用异常: {e}")
    return None

def _score_keyword_match(question: str, kw: str, words: List[str]) -> float:
    """Score how well a fault keyword matches a question. Higher is better."""
    score = 0.0

    # Exact substring match (highest weight)
    if kw in question:
        score += 10.0

    # Character overlap - weight higher for Chinese chars
    kw_set = set(kw)
    q_set = set(question)
    cn_kw = {c for c in kw_set if '一' <= c <= '鿿'}
    cn_q = {c for c in q_set if '一' <= c <= '鿿'}
    if cn_kw:
        cn_overlap = len(cn_kw & cn_q) / len(cn_kw)
        score += cn_overlap * 8.0  # Chinese char overlap is very informative
    char_overlap = len(kw_set & q_set) / len(kw_set) if kw_set else 0
    score += char_overlap * 2.0

    # Word-level overlap via jieba
    kw_words = set(jieba.lcut(kw))
    q_words = set(words)
    word_overlap = len(kw_words & q_words) / len(kw_words) if kw_words else 0
    score += word_overlap * 4.0

    # Bonuses for keyword appearing as a substring of the question (partial match)
    for kw_word in kw_words:
        if len(kw_word) >= 2 and kw_word in question:
            score += 2.0

    # Length bonus (prefer more specific names)
    score += min(len(kw) / 20.0, 1.0)

    return score


def extract_fault_name(question: str) -> Optional[str]:
    # 0. 提取品牌
    brand = extract_brand(question)

    # 1. Priority: recognize error codes
    code_pattern = re.compile(r'([A-Za-z]{1,2}\d{0,2})', re.IGNORECASE)
    match = code_pattern.search(question)
    if match:
        code = match.group(1).upper()
        print(f"[DEBUG] 检测到可能的故障代码: {code}")

        # 1a. 品牌+代码：直接用故障代码节点的 brand 属性筛选
        if brand:
            brand_mapping = load_error_code_mapping(brand=brand)
            if code in brand_mapping:
                fault_name = brand_mapping[code]
                print(f"[DEBUG] 品牌'{brand}' + 代码'{code}' → {fault_name}")
                return fault_name
            print(f"[DEBUG] 品牌'{brand}'无代码'{code}'，回退通用映射")

        # 1b. 通用代码映射
        mapping = load_error_code_mapping()
        if code in mapping:
            fault_name = mapping[code]
            print(f"[DEBUG] 故障代码 {code} 映射到故障: {fault_name}")
            return fault_name
        else:
            print(f"[DEBUG] 故障代码 {code} 未在图谱中找到对应故障，继续常规匹配")

    # 2. Load keyword list (filtered by brand if available)
    fault_keywords = load_fault_keywords()
    if brand:
        # 品牌过滤：优先匹配包含品牌名或有品牌关联的故障
        filtered = [kw for kw in fault_keywords if brand in kw]
        if filtered:
            fault_keywords = filtered + [kw for kw in fault_keywords if kw not in filtered]
            print(f"[DEBUG] 品牌'{brand}'过滤: {len(filtered)} 个直接匹配 + 其余")

    print(f"[DEBUG] 加载的关键词列表({len(fault_keywords)}个)")
    if not fault_keywords:
        print("[DEBUG] 关键词列表为空")
        return None

    # 2. Direct keyword containment check (fast path, no LLM needed)
    # Sort by length descending so longer/more specific matches are found first
    sorted_kws = sorted(fault_keywords, key=len, reverse=True)
    for kw in sorted_kws:
        if len(kw) >= 4 and kw in question:
            print(f"[DEBUG] 直接关键词匹配成功: {kw}")
            return kw

    # 3. Try LLM selection for ambiguous cases
    llm_fault = extract_fault_name_with_llm(question, fault_keywords)
    print(f"[DEBUG] LLM 提取结果: {llm_fault}")
    if llm_fault:
        return llm_fault

    # 4. Scored fallback matching
    print("[DEBUG] 回退到评分匹配")
    words = jieba.lcut(question)
    print(f"[DEBUG] 分词结果: {words}")

    best_kw = None
    best_score = 0.0
    for kw in fault_keywords:
        s = _score_keyword_match(question, kw, words)
        if s > best_score:
            best_score = s
            best_kw = kw

    if best_kw and best_score > 2.0:
        print(f"[DEBUG] 评分匹配成功: '{best_kw}' (得分: {best_score:.1f})")
        return best_kw

    print(f"[DEBUG] 评分匹配失败 (最高分: {best_score:.1f})")
    return None

def handle_query(question: str) -> Dict:
    fault_name = extract_fault_name(question)
    if not fault_name:
        return {
            "question": question,
            "fault_name": None,
            "causes": [],
            "solutions": [],
            "natural_answer": "未能识别出具体故障，请描述现象如'不制冷'或提供故障代码如'E3'。"
        }

    graph = Neo4jOps()
    try:
        info = graph.get_fault_info(fault_name)
        if not info:
            return {
                "question": question,
                "fault_name": fault_name,
                "causes": [],
                "solutions": [],
                "natural_answer": f"未找到故障'{fault_name}'的相关信息，请先上传维修文档。"
            }
    finally:
        graph.close()

    # 格式化输出：每个原因关联其处理方式
    causes_list = []
    solutions_list = []
    for cause in info["causes"]:
        cause_entry = {
            "cause": cause["name"],
            "solutions": []
        }
        for sol in cause["solutions"]:
            sol_text = sol["name"]
            if sol["steps"]:
                sol_text += "（步骤：" + " → ".join(sol["steps"]) + "）"
            cause_entry["solutions"].append(sol_text)
            solutions_list.append(sol_text)
        causes_list.append(cause_entry)

    return {
        "question": question,
        "fault_name": info["fault"]["name"],
        "causes": causes_list,
        "solutions": solutions_list,
        "error_codes": info.get("error_codes", []),
    }