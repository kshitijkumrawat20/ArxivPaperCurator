from typing import List, Literal, Optional

from pydantic import AliasChoices, BaseModel, Field


class AskRequest(BaseModel):
    """Request model for RAG question answering."""

    query: str = Field(..., description="User's question", min_length=1, max_length=1000)
    top_k: int = Field(3, description="Number of top chunks to retrieve", ge=1, le=10)
    use_hybrid: bool = Field(True, description="Use hybrid search (BM25 + vector)")
    model: Optional[str] = Field(None, description="Legacy field accepted for compatibility. Generation uses the server-configured model.")
    categories: Optional[List[str]] = Field(None, description="Filter by arXiv categories")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "What are transformers in machine learning?",
                "top_k": 3,
                "use_hybrid": True,
                "model": None,
                "categories": ["cs.AI", "cs.LG"],
            }
        }


class PaperAskRequest(BaseModel):
    """Traditional RAG controls without global category-search parameters."""

    query: str = Field(..., description="Question about this paper", min_length=1, max_length=1000)
    top_k: int = Field(3, description="Number of paper chunks to retrieve", ge=1, le=10)
    use_hybrid: bool = Field(True, description="Use paper-scoped BM25 + vector retrieval")
    model: Optional[str] = Field(None, description="Legacy field accepted for compatibility. Generation uses the server-configured model.")


class AskResponse(BaseModel):
    """Response model for RAG question answering."""

    query: str = Field(..., description="Original user question")
    answer: str = Field(..., description="Generated answer from LLM")
    sources: List[str] = Field(..., description="PDF URLs of source papers")
    chunks_used: int = Field(..., description="Number of chunks used for generation")
    search_mode: str = Field(..., description="Search mode used: bm25 or hybrid")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "What are transformers in machine learning?",
                "answer": "Transformers are a neural network architecture...",
                "sources": ["https://arxiv.org/pdf/1706.03762.pdf", "https://arxiv.org/pdf/1810.04805.pdf"],
                "chunks_used": 3,
                "search_mode": "hybrid",
            }
        }


class PaperChunkReference(BaseModel):
    """Evidence reference containing only provenance retained in the chunk index."""

    chunk_id: Optional[str] = None
    chunk_index: Optional[int] = None
    section_title: Optional[str] = None
    excerpt: str


class PaperAskResponse(BaseModel):
    query: str
    answer: str
    arxiv_id: str
    source_url: str
    evidence: List[PaperChunkReference]
    chunks_used: int
    retrieval_mode: Literal["bm25", "hybrid"]

class AgenticAskResponse(AskResponse):
    """Response model for agentic RAG question answering."""

    reasoning_steps: List[str] = Field(..., description="Agent's decision-making steps")
    retrieval_attempts: int = Field(..., description="Number of docuement retrieval attempts")
    trace_id: Optional[str] = Field(None, description="Langfuse trace ID for feedback and debugging")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "What are transformers in machine learning?",
                "answer": "Transformers are neural network architectures...",
                "sources": ["https://arxiv.org/pdf/1706.03762.pdf"],
                "chunks_used": 3,
                "search_mode": "hybrid",
                "reasoning_steps": [
                    "Decided to retrieve relevant papers",
                    "Retrieved documents from database",
                    "Generated answer from relevant documents",
                ],
                "retrieval_attempts": 1,
                "trace_id": "abc123-def456-ghi789",
            }
    }

class FeedbackRequest(BaseModel):
    """Request model for user feedback on RAG answer."""

    trace_id: str = Field(..., description = "Langfuse trace ID from the response")
    score: float = Field(..., description = "Feedback score(0-1 or -1 to 1)", ge=-1, le=1)
    comments: Optional[str] = Field(
        None,
        description="Optional user comments for feedback",
        validation_alias=AliasChoices("comments", "comment"),
    )

    class Config:
        json_schema_extra = {
            "example": {
                "trace_id": "abc123-def456-ghi789",
                "score": 0.8,
                "comments": "The answer was helpful and accurate.",
            }
        }

class FeedbackResponse(BaseModel):
    """Response model for feedback submission."""

    success: bool = Field(..., description="Whether feedback was recorded successfully")
    message: str = Field(..., description="Status message")

    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "message": "Feedback recorded successfully",
            }
        }
