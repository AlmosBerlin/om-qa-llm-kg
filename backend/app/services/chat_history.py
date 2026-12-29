import redis
import json
import os
from typing import List, Dict, Optional

redis_client = redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))

def get_session_history(session_id: str) -> List[Dict[str, str]]:
    """获取会话历史，返回消息列表 [{"role": "user", "content": "..."}, ...]"""
    key = f"chat:{session_id}"
    data = redis_client.get(key)
    if data:
        return json.loads(data)
    return []

def add_message(session_id: str, role: str, content: str, ttl: int = 3600):
    """添加一条消息到会话历史，并设置过期时间（默认1小时）"""
    key = f"chat:{session_id}"
    history = get_session_history(session_id)
    history.append({"role": role, "content": content})
    redis_client.setex(key, ttl, json.dumps(history))

def clear_session(session_id: str):
    """清除会话历史"""
    redis_client.delete(f"chat:{session_id}")