# backend/app/routers/query.py
from fastapi import APIRouter
from pydantic import BaseModel
from typing import List, Optional
from app.services.qa import handle_query

router = APIRouter()

class QueryRequest(BaseModel):
    question: str

class QueryResponse(BaseModel):
    question: str
    causes: List[str]
    solutions: List[str]
    fault_name: Optional[str] = None

@router.post("/", response_model=QueryResponse)
async def query(request: QueryRequest):
    result = handle_query(request.question)
    # Flatten structured causes to strings for the frontend
    formatted_causes = []
    for c in result.get("causes", []):
        if isinstance(c, dict):
            cause_text = c["cause"]
            if c.get("solutions"):
                cause_text += " → " + "；".join(c["solutions"])
            formatted_causes.append(cause_text)
        else:
            formatted_causes.append(str(c))
    result["causes"] = formatted_causes
    return QueryResponse(**result)