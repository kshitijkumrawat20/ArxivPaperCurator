from fastapi import APIRouter, Depends, HTTPException
from src.services.citations import cited_sources
from src.config import get_settings
from src.dependencies import AgenticRAGDep, LangfuseDep, consume_user_credit
from src.schema.api.ask import AgenticAskResponse, AskRequest, FeedbackRequest, FeedbackResponse
from src.middleware import rate_limit
from src.services.llm.throttle import retryable
from src.exception import LLMException

router = APIRouter(prefix="/api/v1", tags=["agentic-rag"])


@router.post(
    "/ask-agentic",
    response_model=AgenticAskResponse,
    dependencies=[Depends(rate_limit("llm")), Depends(consume_user_credit, scope="function")],
)
async def ask_agentic(
    request: AskRequest,
    agentic_rag: AgenticRAGDep,
) -> AgenticAskResponse:
    """
    Agentic RAG endpoint with intelligent retrieval and query refinement.

    Features:
    - Decides if retrieval is needed
    - Grades document relevance
    - Rewrites queries if needed
    - Provides reasoning transparency

    The agent will automatically:
    1. Determine if the question requires research paper retrieval
    2. If needed, search for relevant papers
    3. Grade retrieved documents for relevance
    4. Rewrite the query if documents aren't relevant
    5. Generate an answer with citations

    Args:
        request: Question and parameters
        agentic_rag: Injected agentic RAG service

    Returns:
        Answer with sources and reasoning steps

    Raises:
        HTTPException: If processing fails
    """
    try:
        result = await agentic_rag.ask(
            query=request.query,
            model=get_settings().selected_llm_model,
            top_k=request.top_k,
            use_hybrid=request.use_hybrid,
            categories=request.categories,
        )

        return AgenticAskResponse(
            query=result["query"],
            answer=result["answer"],
            sources=cited_sources(result["answer"], result.get("sources", [])),
            chunks_used=request.top_k,
            search_mode="hybrid" if request.use_hybrid else "bm25",
            reasoning_steps=result.get("reasoning_steps", []),
            retrieval_attempts=result.get("retrieval_attempts", 0),
            trace_id=result.get("trace_id"),
        )

    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        if isinstance(e, LLMException) or retryable(e):
            raise HTTPException(status_code=503, detail="Generation is temporarily unavailable") from e
        raise HTTPException(status_code=500, detail="Question processing failed") from e


@router.post("/feedback", response_model=FeedbackResponse)
async def submit_feedback(
    request: FeedbackRequest,
    langfuse_tracer: LangfuseDep,
) -> FeedbackResponse:
    """
    Submit user feedback for an agentic RAG response.

    This endpoint allows users to rate the quality of answers and provide
    optional comments. Feedback is tracked in Langfuse for continuous improvement.

    Args:
        request: Feedback data including trace_id, score, and optional comment
        langfuse_tracer: Injected Langfuse tracer service

    Returns:
        FeedbackResponse indicating success or failure

    Raises:
        HTTPException: If feedback submission fails
    """
    try:
        if not langfuse_tracer:
            raise HTTPException(
                status_code=503,
                detail="Langfuse tracing is disabled. Cannot submit feedback."
            )

        success = langfuse_tracer.submit_feedback(
            trace_id=request.trace_id,
            score=request.score,
            comment=request.comments,
        )

        if success:
            # Flush to ensure feedback is sent immediately
            langfuse_tracer.flush()

            return FeedbackResponse(
                success=True,
                message="Feedback recorded successfully"
            )
        else:
            raise HTTPException(
                status_code=500,
                detail="Failed to submit feedback to Langfuse"
            )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error submitting feedback: {str(e)}"
        )
