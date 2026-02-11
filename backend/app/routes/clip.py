import logging
import uuid
import base64

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
import httpx

from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["clip"])

REDUCTO_UPLOAD_URL = "https://platform.reducto.ai/upload"
REDUCTO_PARSE_URL = "https://platform.reducto.ai/parse"


class ClipRequest(BaseModel):
    image_data: str  # base64-encoded PNG image (data URL or raw base64)
    page_number: int
    paper_id: int


class ClipResponse(BaseModel):
    extracted_text: str
    page_number: int


@router.post("/clip", response_model=ClipResponse)
async def clip_region(req: ClipRequest):
    """
    Receive a cropped image region (base64 PNG):
    1. Upload to Reducto → get file_id
    2. Parse with Reducto (with figure agentic for graphs/charts)
    3. Return extracted text
    """
    if not settings.REDUCTO_API_KEY:
        raise HTTPException(status_code=500, detail="REDUCTO_API_KEY not configured")

    # Decode base64 image
    try:
        img_data = req.image_data
        if "," in img_data:
            img_data = img_data.split(",", 1)[1]
        image_bytes = base64.b64decode(img_data)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image data: {e}")

    if len(image_bytes) < 100:
        raise HTTPException(status_code=400, detail="Image too small")

    # Save temporarily as PNG
    filename = f"clip_{uuid.uuid4().hex}.png"
    clip_path = settings.audio_path / filename
    clip_path.write_bytes(image_bytes)

    auth_headers = {"Authorization": f"Bearer {settings.REDUCTO_API_KEY}"}

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            # Step 1: Upload image to Reducto
            with open(str(clip_path), "rb") as f:
                upload_resp = await client.post(
                    REDUCTO_UPLOAD_URL,
                    headers=auth_headers,
                    files={"file": (filename, f, "image/png")},
                )

            if upload_resp.status_code != 200:
                logger.error(f"Reducto upload error {upload_resp.status_code}: {upload_resp.text[:500]}")
                raise HTTPException(
                    status_code=502,
                    detail=f"Reducto upload failed (HTTP {upload_resp.status_code})"
                )

            upload_data = upload_resp.json()
            file_id = upload_data.get("file_id")
            if not file_id:
                raise HTTPException(status_code=502, detail="Reducto upload returned no file_id")

            logger.info(f"Reducto upload OK: {file_id}")

            # Step 2: Parse with figure agentic enabled (good for graphs/charts)
            parse_body = {
                "input": file_id,
                "enhance": {
                    "agentic": [
                        {"scope": "figure", "advanced_chart_agent": True},
                        {"scope": "table"},
                    ],
                    "summarize_figures": True,
                },
            }

            parse_resp = await client.post(
                REDUCTO_PARSE_URL,
                headers={**auth_headers, "Content-Type": "application/json"},
                json=parse_body,
            )

            if parse_resp.status_code != 200:
                logger.error(f"Reducto parse error {parse_resp.status_code}: {parse_resp.text[:500]}")
                raise HTTPException(
                    status_code=502,
                    detail=f"Reducto parse failed (HTTP {parse_resp.status_code})"
                )

            parse_data = parse_resp.json()
            extracted = _extract_text_from_reducto(parse_data)

            if not extracted.strip():
                extracted = "(No text could be extracted from this region. It may be a purely graphical element.)"

            logger.info(f"Clip OCR extracted {len(extracted)} chars from page {req.page_number}")
            return ClipResponse(extracted_text=extracted, page_number=req.page_number)

    except httpx.HTTPError as e:
        logger.error(f"Reducto request failed: {e}")
        raise HTTPException(status_code=502, detail=f"Reducto request failed: {e}")
    finally:
        try:
            clip_path.unlink()
        except Exception:
            pass


def _extract_text_from_reducto(data: dict) -> str:
    """Parse Reducto ParseResponse to get plain text from chunks."""
    result = data.get("result", {})

    # FullResult has chunks[]
    if isinstance(result, dict) and result.get("type") == "full":
        chunks = result.get("chunks", [])
        parts = []
        for chunk in chunks:
            content = chunk.get("content", "")
            if content.strip():
                parts.append(content.strip())
        return "\n\n".join(parts)

    # Fallback: try to extract from any structure
    if isinstance(result, dict):
        chunks = result.get("chunks", []) or result.get("pages", [])
        parts = []
        for chunk in chunks:
            if isinstance(chunk, dict):
                parts.append(chunk.get("content", "") or chunk.get("text", ""))
            else:
                parts.append(str(chunk))
        return "\n\n".join(p.strip() for p in parts if p.strip())

    if isinstance(result, list):
        parts = []
        for item in result:
            if isinstance(item, dict):
                parts.append(item.get("content", "") or item.get("text", ""))
            elif isinstance(item, str):
                parts.append(item)
        return "\n\n".join(p.strip() for p in parts if p.strip())

    return str(result)
