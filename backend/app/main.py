import os
from fastapi import FastAPI
from fastapi.responses import FileResponse
from app.routers import upload, query, chat

app = FastAPI(
    title="智能设备运维管理系统",
    description="基于知识图谱的设备维修问答系统",
    version="0.1.0"
)

app.include_router(upload.router, prefix="/upload", tags=["文档上传"])
app.include_router(query.router, prefix="/query", tags=["知识问答"])
app.include_router(chat.router, prefix="/chat", tags=["多轮对话"])

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")


@app.get("/")
async def serve_frontend():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))