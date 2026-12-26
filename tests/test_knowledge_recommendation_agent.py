import io
from unittest.mock import MagicMock
import pytest
from pydantic import ValidationError
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate
from app.models.kb import KBChunk, Recommendation
from app.models.session import AgentRun, Message, Session as SessionModel
from app.schemas.kb import ChunkResult, RetrievalResponse
from app.schemas.recommendation import (
    KnowledgeRecommendationInput,
    KnowledgeRecommendationOutput,
)
from app.services.agents.knowledge_recommendation import KnowledgeRecommendationAgent
from app.services.rag.pipeline import RAGPipeline
from app.services.rag.retriever import KnowledgeRetriever, RetrievalError


def _build_multi_section_pdf() -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("1. Standard Shipping and Delivery Times", styles["Heading1"]),
        Paragraph(
            "Standard shipping takes 3 to 5 business days and is free on orders over $50. "
            "Orders under $50 have a flat $4.99 shipping fee.",
            styles["BodyText"],
        ),
        Paragraph("2. Delayed or Missing Packages", styles["Heading1"]),
        Paragraph(
            "If tracking shows delivered but your package is missing, wait 24 hours and check "
            "with neighbors, then contact support within 48 hours for a Lost In Transit claim.",
            styles["BodyText"],
        ),
        Paragraph("3. Refund Processing Timelines", styles["Heading1"]),
        Paragraph(
            "Approved refunds are credited back to your original payment method within 5 to 7 "
            "business days after warehouse inspection.",
            styles["BodyText"],
        ),
    ]
    doc.build(story)
    return buffer.getvalue()


@pytest.mark.asyncio
async def test_relevant_document_retrieval_with_real_rag(
    db_session, test_vector_store, embedding_service
):
    pdf_bytes = _build_multi_section_pdf()
    pipeline = RAGPipeline(vector_store=test_vector_store, embedding_service=embedding_service)
    ingested = pipeline.ingest_document(
        db=db_session,
        file_bytes=pdf_bytes,
        filename="shipping_and_refunds.pdf",
        doc_type="pdf",
        product_domain="ecommerce",
    )

    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.30,
    )
    agent = KnowledgeRecommendationAgent(retriever=retriever)

    output = await agent.recommend(
        KnowledgeRecommendationInput(
            customer_message="Tracking says delivered but I never got my package. What should I do?",
            intent="Delivery issue",
            product_domain="ecommerce",
            top_k=3,
            score_threshold=0.30,
        ),
        db=db_session,
    )

    assert isinstance(output, KnowledgeRecommendationOutput)
    assert output.retrieval_status == "success"
    assert output.total_results >= 1
    assert "Delivery issue:" in output.query_used
    top = output.recommendations[0]
    assert top.document_id == ingested.id
    assert top.source == "shipping_and_refunds.pdf"
    assert top.page_number >= 1
    assert top.relevance_score >= 0.30
    assert top.rank == 1
    assert "missing" in top.content.lower() or "lost in transit" in top.content.lower()


@pytest.mark.asyncio
async def test_multiple_relevant_chunks_ranked_and_deduplicated():
    mock_retriever = MagicMock(spec=KnowledgeRetriever)
    mock_retriever.retrieve.return_value = RetrievalResponse(
        query="Refund request: When will I get my refund?",
        total_results=3,
        has_relevant_evidence=True,
        results=[
            ChunkResult(
                chunk_id=10,
                document_id=2,
                source_filename="refund_policy.pdf",
                page_number=2,
                section="Refund Timelines",
                text="Refunds take 5 to 7 business days.",
                relevance_score=0.72,
                distance=0.28,
                rank=1,
            ),
            ChunkResult(
                chunk_id=11,
                document_id=2,
                source_filename="refund_policy.pdf",
                page_number=2,
                section="Delayed Refund Escalation",
                text="Escalate refunds delayed past 10 business days to Finance.",
                relevance_score=0.91,
                distance=0.09,
                rank=2,
            ),
            ChunkResult(
                chunk_id=10,
                document_id=2,
                source_filename="refund_policy.pdf",
                page_number=2,
                section="Refund Timelines",
                text="Refunds take 5 to 7 business days.",  # duplicate content
                relevance_score=0.68,
                distance=0.32,
                rank=3,
            ),
        ],
        message="Retrieved 3 chunks.",
    )

    agent = KnowledgeRecommendationAgent(retriever=mock_retriever)
    output = await agent.recommend(
        KnowledgeRecommendationInput(
            customer_message="When will I get my refund?",
            intent="Refund request",
            top_k=4,
        )
    )

    assert output.retrieval_status == "success"
    assert output.total_results == 2  # deduplicated
    assert output.recommendations[0].relevance_score == 0.91
    assert output.recommendations[0].rank == 1
    assert output.recommendations[0].section == "Delayed Refund Escalation"
    assert output.recommendations[1].relevance_score == 0.72
    assert output.recommendations[1].rank == 2


@pytest.mark.asyncio
async def test_no_matching_documents_returns_empty_result(
    db_session, test_vector_store, embedding_service
):
    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.50,
    )
    agent = KnowledgeRecommendationAgent(retriever=retriever)

    output = await agent.recommend(
        KnowledgeRecommendationInput(
            customer_message="Can I book a commercial spaceflight to Mars?",
            intent="General inquiry",
            score_threshold=0.75,
        ),
        db=db_session,
    )

    assert output.retrieval_status == "no_evidence"
    assert output.total_results == 0
    assert output.recommendations == []
    assert "No relevant evidence" in output.message


@pytest.mark.asyncio
async def test_invalid_retrieval_output_raises_retrieval_error():
    mock_retriever = MagicMock(spec=KnowledgeRetriever)
    mock_retriever.retrieve.return_value = {"unexpected": "dict"}
    agent = KnowledgeRecommendationAgent(retriever=mock_retriever)

    with pytest.raises(RetrievalError, match="invalid response"):
        await agent.recommend(
            KnowledgeRecommendationInput(customer_message="Where is my order?")
        )


def test_knowledge_recommendation_input_validation():
    with pytest.raises(ValidationError):
        KnowledgeRecommendationInput(customer_message="   ")

    with pytest.raises(ValidationError):
        KnowledgeRecommendationInput(customer_message="Valid query", top_k=0)


@pytest.mark.asyncio
async def test_persist_recommendations_and_agent_run_with_real_rag(
    db_session, test_vector_store, embedding_service
):
    pdf_bytes = _build_multi_section_pdf()
    pipeline = RAGPipeline(vector_store=test_vector_store, embedding_service=embedding_service)
    doc = pipeline.ingest_document(
        db=db_session,
        file_bytes=pdf_bytes,
        filename="shipping_policy.pdf",
        doc_type="pdf",
        product_domain="ecommerce",
    )

    sess = SessionModel(
        id="sess-rec-persist",
        mode="manual",
        product_context="ecommerce",
        scenario="Shipping inquiry",
    )
    db_session.add(sess)
    db_session.flush()

    msg = Message(
        session_id=sess.id,
        sender="customer",
        text="How much is standard shipping under $50?",
        turn_number=1,
    )
    db_session.add(msg)
    db_session.commit()
    db_session.refresh(msg)

    retriever = KnowledgeRetriever(
        vector_store=test_vector_store,
        embedding_service=embedding_service,
        default_top_k=4,
        default_threshold=0.30,
    )
    agent = KnowledgeRecommendationAgent(retriever=retriever)

    output = await agent.recommend(
        KnowledgeRecommendationInput(
            customer_message=msg.text,
            intent="General inquiry",
            product_domain="ecommerce",
            top_k=2,
            score_threshold=0.30,
        ),
        db=db_session,
        session_id=sess.id,
        message_id=msg.id,
    )

    assert output.retrieval_status == "success"
    # Verify General inquiry is not prepended redundantly
    assert output.query_used == msg.text

    saved_recs = db_session.query(Recommendation).filter(Recommendation.message_id == msg.id).all()
    assert len(saved_recs) == output.total_results
    assert saved_recs[0].rank == 1
    assert saved_recs[0].relevance_score > 0.30
    chunk_row = db_session.query(KBChunk).filter(KBChunk.id == saved_recs[0].chunk_id).first()
    assert chunk_row is not None
    assert chunk_row.document_id == doc.id

    run = db_session.query(AgentRun).filter(
        AgentRun.message_id == msg.id,
        AgentRun.agent_name == "knowledge_recommendation",
    ).first()
    assert run is not None
    assert run.status == "success"
