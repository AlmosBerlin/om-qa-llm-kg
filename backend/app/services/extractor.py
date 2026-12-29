# backend/app/services/extractor.py
import json
import re
import os
from typing import Dict, List, Any
import json5
from openai import OpenAI
from .parser import extract_text
from dotenv import load_dotenv

# 尝试导入 json_repair（可选依赖）
try:
    from json_repair import repair_json
    HAS_JSON_REPAIR = True
except ImportError:
    HAS_JSON_REPAIR = False
    print("[WARN] json_repair 未安装，将使用基础 JSON 修复（建议运行: pip install json-repair）")

load_dotenv()
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY")
if not DEEPSEEK_API_KEY:
    raise ValueError("请在 .env 文件中设置 DEEPSEEK_API_KEY")
client = OpenAI(api_key=DEEPSEEK_API_KEY, base_url="https://api.deepseek.com/v1")
MODEL_NAME = "deepseek-chat"

# 注意：所有 JSON 示例中的花括号已转义为双花括号，只有 {text} 是占位符
EXTRACTION_PROMPT = r"""
你是一名空调维修领域的知识抽取专家。请从以下文本中提取所有实体和关系，并**严格**按照下方 JSON 格式返回。

## 实体类型及属性
- 设备 (Device): name, model, brand
- 部件 (Part): name, spec
- 故障现象 (Fault): name, description
- 故障原因 (Cause): name, description
- 处理方式 (Solution): name, steps (字符串列表), tools (字符串列表)
- **故障代码 (ErrorCode): code, description**   # 代码通常为字母数字组合，如 E1、F4

## 关系类型
- 设备 HAS_PART 部件
- 部件 BELONGS_TO 设备
- 故障现象 HAS_CAUSE 故障原因
- 故障原因 HAS_SOLUTION 处理方式
- 处理方式 SOLVES 故障现象
- **故障现象 HAS_ERROR_CODE 故障代码**   # 一个故障现象可能对应多个故障代码

**重要规则**：
1. 一个故障现象可能对应多个故障原因，每个故障原因可能对应一个或多个处理方式。请提取文本中出现的**所有**原因、处理方式和故障代码，不要遗漏。
2. **只输出一个合法的 JSON 对象**，不要输出任何其他解释、注释、markdown 标记（如 ```json ```）。
3. **JSON 语法严格要求**：
   - 所有键值对之间必须用英文逗号 `,` 分隔。
   - 字符串内如果包含双引号 `"` 或反斜杠 `\`，必须转义：`\"` 或 `\\`。
   - 字符串内不要包含未转义的换行符。
   - 数组元素之间也必须用逗号分隔。
4. 输出前请自查：确保没有多余逗号、没有遗漏逗号、所有括号和花括号成对闭合。

## 格式示例（严格遵循）
{{
  "entities": [
    {{
      "type": "Device",
      "name": "格力家用中央空调",
      "properties": {{"model": "H系列", "brand": "格力"}}
    }},
    {{
      "type": "Part",
      "name": "内机主板",
      "properties": {{"spec": "H系列专用"}}
    }},
    {{
      "type": "ErrorCode",
      "name": "E1",
      "properties": {{"code": "E1", "description": "高压保护"}}
    }},
    {{
      "type": "Fault",
      "name": "高压保护故障",
      "properties": {{"description": "系统高压过高"}}
    }},
    {{
      "type": "Cause",
      "name": "室外机散热不良",
      "properties": {{"description": "翅片脏堵或风扇故障"}}
    }},
    {{
      "type": "Solution",
      "name": "清洗室外机",
      "properties": {{
        "steps": ["断电", "清洗翅片", "检查风扇"],
        "tools": ["清洗枪", "万用表"]
      }}
    }}
  ],
  "relations": [
    {{"source": "格力家用中央空调", "relation": "HAS_PART", "target": "内机主板"}},
    {{"source": "高压保护故障", "relation": "HAS_ERROR_CODE", "target": "E1"}},
    {{"source": "高压保护故障", "relation": "HAS_CAUSE", "target": "室外机散热不良"}},
    {{"source": "室外机散热不良", "relation": "HAS_SOLUTION", "target": "清洗室外机"}},
    {{"source": "清洗室外机", "relation": "SOLVES", "target": "高压保护故障"}}
  ]
}}

文本内容：
{text}
"""

def extract_json_from_response(content: str) -> Dict[str, Any]:
    """
    从模型返回的原始文本中提取并修复 JSON。
    优先使用 json_repair（如果可用），否则用内置正则修复。
    """
    # 1. 去除 markdown 代码块标记
    code_block_pattern = r"```(?:json)?\s*([\s\S]*?)\s*```"
    match = re.search(code_block_pattern, content)
    if match:
        content = match.group(1)
    else:
        # 如果没有代码块，尝试直接找到第一个 '{' 和最后一个 '}'
        start = content.find('{')
        end = content.rfind('}')
        if start != -1 and end != -1 and end > start:
            content = content[start:end+1]
    content = content.strip()

    # 2. 如果安装了 json_repair，优先使用它（能处理绝大部分语法错误）
    if HAS_JSON_REPAIR:
        try:
            repaired = repair_json(content)
            return json.loads(repaired)
        except Exception as e:
            print(f"[WARN] json_repair 修复失败: {e}，将回退到手工修复。")

    # 3. 手工修复常见 JSON 问题（作为备用方案）
    # 3.1 修复对象/数组之间缺失的逗号
    content = re.sub(r'}\s*{', '},{', content)
    content = re.sub(r']\s*{', '],{', content)
    content = re.sub(r'}\s*\[', '},[', content)
    content = re.sub(r']\s*\[', '],[', content)

    # 3.2 修复属性之间缺失的逗号（例如 "a":1 "b":2  -> "a":1, "b":2）
    content = re.sub(r'(?<=[0-9a-zA-Z"])\s+(?="[^"]+":)', ', ', content)
    # 更激进：将 "值" "下一个键":  => "值", "下一个键":
    content = re.sub(r'("\s*[^"]*"\s*)\s+("\s*[^"]*"\s*:)', r'\1, \2', content)

    # 3.3 修复数组元素之间缺失的逗号（值 值 => 值,值）
    content = re.sub(r'(?<=[0-9a-zA-Z"])\s+(?=[0-9a-zA-Z"])', ', ', content)

    # 3.4 删除多余尾随逗号（{..., } 或 [..., ] 中的最后一个逗号）
    content = re.sub(r',\s*}', '}', content)
    content = re.sub(r',\s*]', ']', content)

    # 4 尝试用 json5 解析（json5 对尾部逗号等更宽容）
    try:
        return json5.loads(content)
    except Exception as e:
        # 最后尝试标准 json
        try:
            return json.loads(content)
        except json.JSONDecodeError as e2:
            error_pos = e2.pos if hasattr(e2, 'pos') else 0
            start_pos = max(0, error_pos - 100)
            end_pos = min(len(content), error_pos + 100)
            snippet = content[start_pos:end_pos]
            print(f"[ERROR] JSON 解析失败，位置 {error_pos} 附近: ...{snippet}...")
            raise ValueError(f"无法解析 JSON: {e2.msg}") from e2

def extract_entities_and_relations(text: str, max_chunk_size: int = 2000, overlap: int = 200) -> Dict:
    """
    分块抽取实体关系，并合并结果。
    """
    # 分块逻辑（保留原状）
    paragraphs = text.split('\n')
    chunks = []
    current_chunk = ""
    for para in paragraphs:
        if len(current_chunk) + len(para) + 1 <= max_chunk_size:
            if current_chunk:
                current_chunk += "\n" + para
            else:
                current_chunk = para
        else:
            if current_chunk:
                chunks.append(current_chunk)
            if overlap > 0 and current_chunk:
                overlay = current_chunk[-overlap:]
                current_chunk = overlay + "\n" + para
            else:
                current_chunk = para
    if current_chunk:
        chunks.append(current_chunk)

    print(f"[INFO] 文档分块数量: {len(chunks)} (块大小 ≤{max_chunk_size})")

    all_entities = []
    all_relations = []

    for idx, chunk in enumerate(chunks, 1):
        print(f"[INFO] 正在处理第 {idx}/{len(chunks)} 块，长度: {len(chunk)}")
        # 移除强制截断 [:2500]，直接使用完整 chunk
        input_text = chunk
        prompt = EXTRACTION_PROMPT.format(text=input_text)
        try:
            response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": "你是一个专业的知识抽取助手，请严格按 JSON 格式返回。"},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.2,
                max_tokens=4000,          # 增大 max_tokens，防止输出被截断
                response_format={"type": "json_object"}
            )
            content = response.choices[0].message.content.strip()
            batch_result = extract_json_from_response(content)
            entities = batch_result.get("entities", [])
            relations = batch_result.get("relations", [])
            all_entities.extend(entities)
            all_relations.extend(relations)
            print(f"[INFO] 第 {idx} 块抽取到 {len(entities)} 个实体，{len(relations)} 个关系")
        except Exception as e:
            print(f"[ERROR] 第 {idx} 块抽取失败: {e}")
            continue

    # 合并实体（去重，合并属性）
    entity_map = {}
    for ent in all_entities:
        key = (ent.get("type"), ent.get("name"))
        if key not in entity_map:
            entity_map[key] = ent
        else:
            existing_props = entity_map[key].get("properties", {})
            new_props = ent.get("properties", {})
            existing_props.update(new_props)
            entity_map[key]["properties"] = existing_props
    merged_entities = list(entity_map.values())
    merged_relations = all_relations

    print(f"[INFO] 合并后实体数量: {len(merged_entities)}，关系数量: {len(merged_relations)}")
    return {"entities": merged_entities, "relations": merged_relations}

def detect_brand_from_filename(filename: str) -> str:
    """从文件名识别品牌。"""
    brand_patterns = [
        ("格力", ["格力", "gree"]),
        ("美的", ["美的", "midea", "MDV"]),
        ("大金", ["大金", "daikin", "VRV"]),
        ("海尔", ["海尔", "haier"]),
    ]
    fname_lower = filename.lower()
    for brand, keywords in brand_patterns:
        for kw in keywords:
            if kw.lower() in fname_lower:
                return brand
    return ""


def extract_from_file(file_path: str) -> Dict:
    """从文件抽取实体关系，自动识别品牌。"""
    brand = detect_brand_from_filename(os.path.basename(file_path))
    text = extract_text(file_path)
    result = extract_entities_and_relations(text)
    result["brand"] = brand
    return result