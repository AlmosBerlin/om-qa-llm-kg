from fastapi import APIRouter, UploadFile, File, HTTPException
import os
from app.services.parser import extract_text
from app.services.extractor import extract_entities_and_relations
from app.services.graph import Neo4jOps
import traceback
import json

router = APIRouter()

# 注意：这里 data/raw 的路径相对于运行目录（即 backend 目录）
# 为了让文件保存到根目录的 data/raw，使用绝对路径
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
UPLOAD_DIR = os.path.join(BASE_DIR, "data", "raw")
os.makedirs(UPLOAD_DIR, exist_ok=True)

@router.post("/")
async def upload_file(file: UploadFile = File(...)):
    """
    上传 PDF 或 Word 文档，保存到 data/raw 目录
    """
    allowed_extensions = ('.pdf', '.docx')
    if not file.filename.lower().endswith(allowed_extensions):
        raise HTTPException(status_code=400, detail="只支持 PDF 或 Word 文档")

    file_path = os.path.join(UPLOAD_DIR, file.filename)
    try:
        content = await file.read()
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"文件保存失败: {str(e)}")

    try:
        text = extract_text(file_path)
    except Exception as e:
        print("文档解析异常：", traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"文档解析失败: {str(e)}")

    # 调用 LLM 抽取实体和关系
    try:
        extraction = extract_entities_and_relations(text)
        print("[DEBUG] 抽取结果 JSON:", json.dumps(extraction, ensure_ascii=False, indent=2))
    except Exception as e:
        print("信息抽取异常：", traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"信息抽取失败: {str(e)}")

    # 存入 Neo4j
    try:
        graph = Neo4jOps()
        graph.create_from_extraction(extraction)
        graph.close()
    except Exception as e:
        print("图谱构建异常：", traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"图谱构建失败: {str(e)}")

    return {
        "filename": file.filename,
        "status": "上传成功，知识已入库",
        "path": file_path,
        "extraction": extraction  # 可选，返回抽取结果供调试
    }