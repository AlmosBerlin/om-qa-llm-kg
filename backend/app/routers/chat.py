from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional, List
from app.services.graph import Neo4jOps
from app.services.qa import extract_fault_name
from app.services.chat_history import get_session_history, add_message, clear_session
from app.services.llm_answer import generate_natural_answer

router = APIRouter()

class ChatRequest(BaseModel):
    session_id: str
    question: str
    clear_history: Optional[bool] = False


class ChatResponse(BaseModel):
    answer: str
    session_id: str
    fault_name: Optional[str] = None
    causes: list = []
    solutions: list = []


@router.post("/", response_model=ChatResponse)
async def chat(request: ChatRequest):
    if request.clear_history:
        clear_session(request.session_id)
        return ChatResponse(
            answer="对话历史已清除。", session_id=request.session_id,
            fault_name=None, causes=[], solutions=[]
        )

    history = get_session_history(request.session_id)

    # Step 1: 实体链接
    fault_name = extract_fault_name(request.question)

    # Step 2: 图谱查询
    info = None
    causes_list = []
    solutions_list = []
    if fault_name:
        graph = Neo4jOps()
        try:
            info = graph.get_fault_info(fault_name)
        finally:
            graph.close()

    # Step 3: 格式化输出
    if info:
        for c in info.get("causes", []):
            cause_entry = {"cause": c["name"], "solutions": []}
            for sol in c.get("solutions", []):
                sol_text = sol["name"]
                if sol.get("steps"):
                    sol_text += "（步骤：" + " → ".join(sol["steps"]) + "）"
                cause_entry["solutions"].append(sol_text)
                solutions_list.append(sol_text)
            causes_list.append(cause_entry)

    # Step 4: 生成自然语言答案
    natural_answer = generate_natural_answer(request.question, info or {}, history)

    # Step 5: 保存历史
    add_message(request.session_id, "user", request.question)
    add_message(request.session_id, "assistant", natural_answer)

    return ChatResponse(
        answer=natural_answer,
        session_id=request.session_id,
        fault_name=fault_name,
        causes=causes_list,
        solutions=solutions_list,
    )
