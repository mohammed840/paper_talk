from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime


class UploadURLRequest(BaseModel):
    url: str


class PaperResponse(BaseModel):
    id: int
    title: str
    filename: Optional[str] = None
    source_url: Optional[str] = None
    file_path: Optional[str] = None
    status: str
    total_pages: int
    error_message: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class Citation(BaseModel):
    page: int
    quote: str


class RetrievedChunk(BaseModel):
    page_start: int
    page_end: int
    chunk_preview: str
    score: float = 0.0


class ChatRequest(BaseModel):
    paper_id: int
    chat_id: Optional[int] = None
    message: str
    mode: str = "text"  # text or voice
    current_page: Optional[int] = None
    clip_context: Optional[str] = None  # Reducto-extracted text from a clipped region


class ChatResponse(BaseModel):
    chat_id: int
    answer: str
    citations: List[Citation] = []
    retrieved: List[RetrievedChunk] = []


class TTSRequest(BaseModel):
    text: str
    voice: Optional[str] = None


class TTSResponse(BaseModel):
    audio_url: str


class STTResponse(BaseModel):
    text: str


class VoiceChatResponse(BaseModel):
    transcript: str
    answer: str
    citations: List[Citation] = []
    audio_url: str


class ProcessResponse(BaseModel):
    status: str
    total_pages: int = 0
    total_chunks: int = 0
    message: str = ""
