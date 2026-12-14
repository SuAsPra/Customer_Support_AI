
import uuid
import re
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    UploadFile,
    File,
    HTTPException,
    Query,
    status
)

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db

from app.schemas.knowledge_base import (
    KnowledgeDocumentResponse,
    RetrievalResponse
)

from app.services.rag_service import (
    ingest_document,
    retrieve_knowledge,
    get_all_documents,
    get_document_by_id,
    delete_document
)


# --------------------------------------------------
# ROUTER
# --------------------------------------------------

router = APIRouter(
    prefix="/knowledge-base",
    tags=["Knowledge Base & RAG"]
)


# --------------------------------------------------
# SHORT RAG RESULT PREVIEW
# --------------------------------------------------

def create_result_preview(
    content: str,
    query: str,
    max_chars: int = 260
) -> str:

    # Clean unnecessary whitespace
    content = re.sub(r"\s+", " ", content).strip()

    # Split content into sentences
    sentences = re.split(
        r"(?<=[.!?])\s+",
        content
    )

    # Remove common words from query
    stop_words = {
        "what", "is", "the", "a", "an",
        "how", "when", "where", "why",
        "can", "do", "does", "my", "for",
        "to", "of", "in", "on", "and",
        "i", "we", "you", "your"
    }

    query_words = {
        word.lower()
        for word in re.findall(r"\w+", query)
        if word.lower() not in stop_words
    }

    # Rank sentences by matching query terms
    ranked_sentences = []

    for index, sentence in enumerate(sentences):

        sentence_words = {
            word.lower()
            for word in re.findall(r"\w+", sentence)
        }

        score = len(
            query_words.intersection(sentence_words)
        )

        if sentence.strip():
            ranked_sentences.append(
                (score, index, sentence.strip())
            )

    # Select the two most relevant sentences
    ranked_sentences.sort(
        key=lambda item: (-item[0], item[1])
    )

    selected = ranked_sentences[:2]

    # Restore original sentence order
    selected.sort(key=lambda item: item[1])

    preview = " ".join(
        item[2] for item in selected
    )

    # Fallback if no useful sentence is found
    if not preview:
        preview = content

    # Limit response length
    if len(preview) > max_chars:
        preview = preview[:max_chars].rsplit(
            " ", 1
        )[0].rstrip(" ,;:") + "..."

    return preview


# --------------------------------------------------
# UPLOAD PDF
# --------------------------------------------------

@router.post(
    "/upload",
    response_model=KnowledgeDocumentResponse,
    status_code=status.HTTP_201_CREATED
)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required"
        )

    if Path(file.filename).suffix.lower() != ".pdf":
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported"
        )

    file_content = await file.read()

    max_size = settings.max_upload_size_mb * 1024 * 1024

    if len(file_content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {settings.max_upload_size_mb} MB limit"
        )

    if not file_content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty"
        )

    if not file_content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="Invalid PDF file"
        )

    stored_filename = f"{uuid.uuid4()}.pdf"

    file_path = (
        settings.upload_directory / stored_filename
    )

    file_path.write_bytes(file_content)

    try:

        document = ingest_document(
            db=db,
            file_path=file_path,
            original_filename=file.filename
        )

        return document

    except ValueError as exc:

        file_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=422,
            detail=str(exc)
        )

    except Exception as exc:

        file_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=500,
            detail=f"Document processing failed: {str(exc)}"
        )


# --------------------------------------------------
# LIST DOCUMENTS
# --------------------------------------------------

@router.get(
    "/documents",
    response_model=list[KnowledgeDocumentResponse]
)
def list_documents(
    db: Session = Depends(get_db)
):

    return get_all_documents(db)


# --------------------------------------------------
# GET DOCUMENT BY ID
# --------------------------------------------------

@router.get(
    "/documents/{document_id}",
    response_model=KnowledgeDocumentResponse
)
def get_document(
    document_id: str,
    db: Session = Depends(get_db)
):

    document = get_document_by_id(
        db,
        document_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    return document


# --------------------------------------------------
# DELETE DOCUMENT
# --------------------------------------------------

@router.delete(
    "/documents/{document_id}"
)
def remove_document(
    document_id: str,
    db: Session = Depends(get_db)
):

    document = get_document_by_id(
        db,
        document_id
    )

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="Document not found"
        )

    delete_document(
        db,
        document
    )

    return {
        "message": "Document deleted successfully",
        "document_id": document_id
    }


# --------------------------------------------------
# SEMANTIC SEARCH
# --------------------------------------------------

@router.post(
    "/retrieve",
    response_model=RetrievalResponse
)
def search_knowledge_base(
    query: str = Query(
        ...,
        min_length=3,
        description="Customer question or search query"
    ),

    top_k: int = Query(
        default=5,
        ge=1,
        le=20
    )
):

    # Retrieve original full chunks
    results = retrieve_knowledge(
        query=query,
        top_k=top_k
    )

    # Create short previews only for API display
    formatted_results = []

    for result in results:

        formatted_result = result.copy()

        formatted_result["content"] = create_result_preview(
            content=result.get("content", ""),
            query=query
        )

        formatted_results.append(formatted_result)
    return {
        "query": query,
        "total_results": len(formatted_results),
        "results": formatted_results
    }
