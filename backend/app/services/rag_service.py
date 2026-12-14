import uuid
import re

from pathlib import Path

import fitz
import chromadb

from sentence_transformers import SentenceTransformer

from sqlalchemy.orm import Session

from app.core.config import settings

from app.db.models import (
    KnowledgeDocument,
    KnowledgeChunk
)


# --------------------------------------------------
# CHROMADB INITIALIZATION
# --------------------------------------------------

chroma_client = chromadb.PersistentClient(
    path=str(settings.chroma_persist_directory)
)

collection = chroma_client.get_or_create_collection(
    name="shopease_knowledge_base",
    metadata={"hnsw:space": "cosine"}
)


# --------------------------------------------------
# EMBEDDING MODEL
# --------------------------------------------------

_embedding_model = None


def get_embedding_model():

    global _embedding_model

    if _embedding_model is None:

        print("Loading embedding model...")

        _embedding_model = SentenceTransformer(
            settings.embedding_model
        )

        print("Embedding model loaded successfully")

    return _embedding_model


# --------------------------------------------------
# PDF TEXT EXTRACTION
# --------------------------------------------------

def extract_text_from_pdf(
    file_path: str | Path
) -> str:

    text = []

    document = fitz.open(file_path)

    try:

        for page in document:

            page_text = page.get_text("text")

            if page_text.strip():

                text.append(page_text)

    finally:

        document.close()

    return "\n".join(text)


# --------------------------------------------------
# TEXT CLEANING
# --------------------------------------------------

def clean_text(text: str) -> str:

    text = re.sub(
        r"\s+",
        " ",
        text
    )

    return text.strip()


# --------------------------------------------------
# TEXT CHUNKING
# --------------------------------------------------

def chunk_text(
    text: str,
    chunk_size: int | None = None,
    overlap: int | None = None
) -> list[str]:

    chunk_size = chunk_size or settings.chunk_size

    overlap = overlap or settings.chunk_overlap

    words = text.split()

    if not words:

        return []

    if overlap >= chunk_size:

        raise ValueError(
            "Chunk overlap must be smaller than chunk size"
        )

    chunks = []

    start = 0

    while start < len(words):

        end = start + chunk_size

        chunk = " ".join(
            words[start:end]
        )

        if chunk.strip():

            chunks.append(chunk)

        if end >= len(words):

            break

        start = end - overlap

    return chunks


# --------------------------------------------------
# EMBEDDING GENERATION
# --------------------------------------------------

def generate_embeddings(
    texts: list[str]
) -> list[list[float]]:

    model = get_embedding_model()

    embeddings = model.encode(
        texts,
        batch_size=32,
        show_progress_bar=False,
        normalize_embeddings=True
    )

    return embeddings.tolist()


# --------------------------------------------------
# DOCUMENT INGESTION
# --------------------------------------------------

def ingest_document(
    db: Session,
    file_path: str | Path,
    original_filename: str
) -> KnowledgeDocument:

    file_path = Path(file_path)

    # Extract PDF content
    extracted_text = extract_text_from_pdf(
        file_path
    )

    extracted_text = clean_text(
        extracted_text
    )

    if not extracted_text:

        raise ValueError(
            "The PDF contains no extractable text"
        )

    # Generate chunks
    chunks = chunk_text(
        extracted_text
    )

    if not chunks:

        raise ValueError(
            "No text chunks were generated"
        )

    # Generate document ID
    document_id = str(uuid.uuid4())

    # Generate embeddings
    embeddings = generate_embeddings(
        chunks
    )

    # Prepare ChromaDB identifiers
    chunk_ids = [
        f"{document_id}_{index}"
        for index in range(len(chunks))
    ]

    # Prepare metadata
    chunk_metadata = [
        {
            "document_id": document_id,
            "document_title": original_filename,
            "chunk_index": index
        }
        for index in range(len(chunks))
    ]

    # Create document record
    document = KnowledgeDocument(
        id=document_id,
        title=Path(original_filename).stem,
        filename=original_filename,
        file_path=str(file_path),
        source_type="pdf",
        status="processed",
        total_chunks=len(chunks)
    )

    db.add(document)

    db.flush()

    # Create database chunk records
    database_chunks = []

    for index, chunk in enumerate(chunks):

        database_chunk = KnowledgeChunk(
            document_id=document_id,
            chunk_index=index,
            content=chunk,
            embedding_id=chunk_ids[index],
            chunk_metadata={
                "source": original_filename,
                "chunk_index": index
            }
        )

        database_chunks.append(
            database_chunk
        )

    db.add_all(database_chunks)

    # Add embeddings to ChromaDB
    collection.add(
        ids=chunk_ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=chunk_metadata
    )

    try:

        db.commit()

        db.refresh(document)

    except Exception:

        db.rollback()

        # Remove embeddings if database commit fails
        collection.delete(
            where={
                "document_id": document_id
            }
        )

        raise

    return document


# --------------------------------------------------
# SEMANTIC RETRIEVAL
# --------------------------------------------------

def retrieve_knowledge(
    query: str,
    top_k: int | None = None
) -> list[dict]:

    query = query.strip()

    if not query:

        return []

    top_k = top_k or settings.retrieval_top_k

    total_chunks = collection.count()

    if total_chunks == 0:

        return []

    top_k = min(
        top_k,
        total_chunks
    )

    # Generate query embedding
    query_embedding = generate_embeddings(
        [query]
    )[0]

    # Search ChromaDB
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=[
            "documents",
            "metadatas",
            "distances"
        ]
    )

    retrieved_chunks = []

    documents = results.get("documents", [[]])[0]

    metadatas = results.get("metadatas", [[]])[0]

    distances = results.get("distances", [[]])[0]

    ids = results.get("ids", [[]])[0]

    for index, content in enumerate(documents):

        distance = distances[index]

        similarity = max(
            0.0,
            min(
                1.0,
                1.0 - distance
            )
        )

        retrieved_chunks.append(
            {
                "chunk_id": ids[index],
                "content": content,
                "metadata": metadatas[index],
                "distance": distance,
                "similarity": similarity
            }
        )

    return retrieved_chunks


# --------------------------------------------------
# DOCUMENT LISTING
# --------------------------------------------------

def get_all_documents(
    db: Session
) -> list[KnowledgeDocument]:

    return (
        db.query(KnowledgeDocument)
        .order_by(
            KnowledgeDocument.uploaded_at.desc()
        )
        .all()
    )


# --------------------------------------------------
# DOCUMENT RETRIEVAL
# --------------------------------------------------

def get_document_by_id(
    db: Session,
    document_id: str
) -> KnowledgeDocument | None:

    return (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.id == document_id
        )
        .first()
    )


# --------------------------------------------------
# DOCUMENT DELETION
# --------------------------------------------------

def delete_document(
    db: Session,
    document: KnowledgeDocument
) -> None:

    document_id = document.id

    file_path = Path(
        document.file_path
    )

    # Delete vectors from ChromaDB
    collection.delete(
        where={
            "document_id": document_id
        }
    )

    # Delete database document
    db.delete(document)

    db.commit()

    # Delete original PDF
    if file_path.exists():

        file_path.unlink()