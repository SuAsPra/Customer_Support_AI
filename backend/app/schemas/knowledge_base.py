from datetime import datetime

from pydantic import BaseModel, ConfigDict


# --------------------------------------------------
# DOCUMENT RESPONSE
# --------------------------------------------------

class KnowledgeDocumentResponse(BaseModel):

    id: str

    title: str

    filename: str

    source_type: str

    status: str

    total_chunks: int

    uploaded_at: datetime

    model_config = ConfigDict(
        from_attributes=True
    )


# --------------------------------------------------
# RETRIEVED CHUNK
# --------------------------------------------------

class RetrievedChunk(BaseModel):

    chunk_id: str

    content: str

    metadata: dict

    distance: float

    similarity: float


# --------------------------------------------------
# RETRIEVAL RESPONSE
# --------------------------------------------------

class RetrievalResponse(BaseModel):

    query: str

    total_results: int

    results: list[RetrievedChunk]