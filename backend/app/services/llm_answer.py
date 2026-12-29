import requests
import os
from typing import List, Dict

OLLAMA_BASE_URL = "http://localhost:11434/v1"
MODEL_NAME = os.getenv("CHAT_MODEL", "deepseek-r1:14b")


def generate_natural_answer(question: str, fault_info: Dict, history: List[Dict[str, str]]) -> str:
    if not fault_info:
        return "未在知识库中找到相关故障信息，请提供故障代码或描述具体现象。"

    fault_name = fault_info['fault']['name']

    # 构建紧凑数据
    lines = []
    for c in fault_info.get('causes', []):
        sols = []
        for s in c.get('solutions', []):
            steps = "→".join(s.get('steps', []))
            t = s['name'] + (f"（{steps}）" if steps else "")
            sols.append(t)
        lines.append(f"• {c['name']} —— {'；'.join(sols)}")
    data = "\n".join(lines)

    prompt = f"""用户问题：{question}

故障名称：{fault_name}

以下是该故障在维修手册中记录的全部原因和处理方式：
{data}

---
把以上内容整理成回复，按如下格式输出，不要多也不要少：

关于{question}，根据维修手册，此故障可能的原因及处理方式如下：

【类别名】
原因描述，处理方式描述；原因描述，处理方式描述。

【类别名】
原因描述，处理方式描述；原因描述，处理方式描述。

要求：
1. 按原因类型分成几个类别，类别名自拟（如系统压力、电气控制、管路换热、安装结构）
2. 每个类别一个段落，用【】标注类别名，段落之间空一行
3. 段落内用自然的完整句子串联，不用"原因""处理"标签，不用序号
4. 覆盖全部条目"""

    payload = {
        "model": MODEL_NAME,
        "messages": [
            {"role": "system", "content": "你是空调维修手册撰写员。按指定格式输出，不多字不少字。"},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.1,
        "max_tokens": 4096,
        "options": {"num_predict": 4096},
    }
    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/chat/completions",
            json=payload, headers={"Content-Type": "application/json"},
            timeout=180
        )
        if response.status_code == 200:
            return response.json()["choices"][0]["message"]["content"].strip()
        return "抱歉，服务暂时不可用。"
    except Exception:
        return "抱歉，网络异常，请稍后重试。"
