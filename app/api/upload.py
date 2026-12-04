import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
import re
import uuid
from fastapi import APIRouter, UploadFile, File, BackgroundTasks, HTTPException
import pymupdf4llm
from langchain_text_splitters import RecursiveCharacterTextSplitter, Language
from qdrant_client.models import PointStruct, Filter, FieldCondition, MatchValue
from app.core.qdrant_client import client as qdrant_client, COLLECTION_NAME, init_qdrant, get_embeddings, ingest_documents
from app.core.database import record_document, list_documents, delete_document
from app.config import settings

router = APIRouter(prefix="/api", tags=["upload"])
UPLOAD_DIR = os.path.abspath("./data/knowledge_base")
os.makedirs(UPLOAD_DIR, exist_ok=True)

def chunk_text(text: str, chunk_size: int = 1800, overlap: int = 350) -> list[str]:
    """Splits markdown document into logical chunks while preserving parent section context.
    
    Ensures every chunk carries its parent section heading (e.g. [Section 2.2 Priority Classification],
    [Section 5 Escalation Procedures]) and keeps adjacent table rows together with overlap.
    """
    if not text or not text.strip():
        return []
    # Normalize broken words across <br> tags produced by PDF converters
    cleaned = re.sub(r'([a-zA-Z]{2,})<br\s*/?>([a-zA-Z]{1,2}\b)', r'\1\2', text, flags=re.IGNORECASE)
    cleaned = re.sub(r'([a-zA-Z]+)-<br\s*/?>([a-zA-Z]+)', r'\1-\2', cleaned)
    cleaned = re.sub(r'<br\s*/?>', ' ', cleaned, flags=re.IGNORECASE)

    heading_regex = re.compile(r'(?m)^(#{1,4}\s+.*)$')
    parts = heading_regex.split(cleaned)
    
    sections = []
    current_h2 = ''
    current_h3_4 = ''
    
    if parts and parts[0].strip():
        sections.append(('General Overview', parts[0].strip()))
        
    for i in range(1, len(parts), 2):
        raw_heading = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ''
        clean_title = re.sub(r'^#+\s*', '', raw_heading).replace('**', '').replace('__', '').strip()
        
        if raw_heading.startswith('## '):
            current_h2 = clean_title
            current_h3_4 = ''
            label = current_h2
        elif raw_heading.startswith('### ') or raw_heading.startswith('#### '):
            current_h3_4 = clean_title
            label = f'{current_h2} - {current_h3_4}' if current_h2 else current_h3_4
        else:
            label = clean_title
            
        full_sec = f'{raw_heading}\n{body}'.strip()
        sections.append((label, full_sec))
        
    splitter = RecursiveCharacterTextSplitter.from_language(
        language=Language.MARKDOWN,
        chunk_size=chunk_size,
        chunk_overlap=overlap,
    )
    
    result_chunks = []
    for label, sec_content in sections:
        header_tag = f'[{label}]'
        if len(sec_content) <= chunk_size:
            c = sec_content if sec_content.startswith('#') else f'{header_tag}\n{sec_content}'
            if header_tag.lower() not in c.lower():
                c = f'{header_tag}\n{c}'
            result_chunks.append(c)
        else:
            sub_chunks = splitter.split_text(sec_content)
            for sc in sub_chunks:
                sc_str = sc.strip()
                if not sc_str:
                    continue
                if header_tag.lower() not in sc_str.lower():
                    sc_str = f'{header_tag}\n{sc_str}'
                result_chunks.append(sc_str)
                
    return result_chunks

async def process_document_background(file_path: str, filename: str):
    """Background task handler: extracts markdown text, generates dense + sparse vectors, and upserts to Qdrant."""
    try:
        raw_text = ""
        if filename.lower().endswith(".pdf"):
            # 100% offline local extraction preserving Markdown tables (| Col 1 | Col 2 |)
            raw_text = pymupdf4llm.to_markdown(file_path)
        else:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                raw_text = f.read()

        if not raw_text.strip():
            await record_document(filename, 0, status="failed_empty")
            return

        chunks = chunk_text(raw_text)
        await init_qdrant()

        metadatas = [
            {"source_file": filename, "source": filename, "chunk_index": idx}
            for idx in range(len(chunks))
        ]

        indexed_count = await ingest_documents(texts=chunks, metadatas=metadatas)

        await record_document(filename, indexed_count, status="indexed")
        print(f"[Ingestion Complete] Successfully indexed {indexed_count} hybrid chunks from {filename}")

    except Exception as e:
        print(f"[Ingestion Failed] Error processing {filename}: {str(e)}")
        await record_document(filename, 0, status=f"failed: {str(e)}")

@router.post("/upload", status_code=202)
async def upload_document(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    allowed_extensions = (".pdf", ".txt", ".md")
    if not any(file.filename.lower().endswith(ext) for ext in allowed_extensions):
        raise HTTPException(status_code=400, detail="Unsupported file format. Upload PDF, TXT, or MD.")

    safe_path = os.path.join(UPLOAD_DIR, file.filename)
    with open(safe_path, "wb") as f:
        content = await file.read()
        f.write(content)

    await record_document(file.filename, 0, status="processing")
    background_tasks.add_task(process_document_background, safe_path, file.filename)

    return {
        "status": "queued",
        "message": f"Document '{file.filename}' uploaded successfully. Background indexing started.",
        "filename": file.filename
    }

@router.get("/documents")
async def get_uploaded_documents():
    docs = await list_documents()
    return {"documents": docs}

@router.delete("/documents/{filename}")
async def remove_document(filename: str):
    # Prevent path traversal attacks
    clean_name = os.path.basename(filename)
    physical_file_path = os.path.join(UPLOAD_DIR, clean_name)
    
    # 1. Remove physical file from disk so it is never resurrected during re-indexing
    if os.path.exists(physical_file_path):
        try:
            os.remove(physical_file_path)
            print(f"[Physical File Removed] Deleted {physical_file_path} from knowledge_base.")
        except Exception as e:
            print(f"[WARN] Failed to delete physical file {physical_file_path}: {e}")

    # 2. Remove document metadata from SQLite
    await delete_document(clean_name)

    # 3. Remove corresponding points from Qdrant vector store
    try:
        from app.core.qdrant_client import get_qdrant_client, COLLECTION_NAME
        qc = get_qdrant_client()
        if qc:
            await qc.delete(
                collection_name=COLLECTION_NAME,
                points_selector=Filter(
                    should=[
                        FieldCondition(key="source_file", match=MatchValue(value=clean_name)),
                        FieldCondition(key="source", match=MatchValue(value=clean_name)),
                    ]
                )
            )
    except Exception as e:
        print(f"[WARN] Failed to delete points for {clean_name} from Qdrant: {e}")
    return {"status": "deleted", "filename": clean_name}
