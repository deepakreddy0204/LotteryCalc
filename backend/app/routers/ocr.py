"""OCR endpoint.

On-device OCR uses Google ML Kit (expo-ml-kit text recognition). This server
endpoint is a fallback / hybrid option: it accepts a base64 image and extracts
the printed ticket number using pytesseract when available. If no OCR engine is
installed on the server, it returns found=false so the mobile app falls back to
manual entry (which the workflow always allows via "Edit Number").
"""
import re
import base64
import io

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User
from ..schemas import OcrRequest, OcrResponse
from ..auth import get_current_user

router = APIRouter(prefix="/api/ocr", tags=["ocr"])

# Lottery printed numbers are usually 5-12 digit sequences (sometimes with a
# check letter). Prefer candidates near keywords like TICKET / # / NO.
_NUM_RE = re.compile(r"\b([A-Z]?[\d][\d\s-]{3,15}\d)\b")


def _normalize(candidate: str) -> str:
    return re.sub(r"[\s-]", "", candidate).upper()


@router.post("/ticket-number", response_model=OcrResponse)
def read_ticket_number(body: OcrRequest, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    raw_lines: list[str] = []
    try:
        from PIL import Image
        import pytesseract
        img = Image.open(io.BytesIO(base64.b64decode(body.image_base64)))
        text = pytesseract.image_to_string(img)
        raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    except Exception:
        # No server-side OCR engine — client should use on-device ML Kit.
        return OcrResponse(ticket_number=None, confidence=0.0, raw_lines=[])

    best, best_score = None, -1.0
    for ln in raw_lines:
        upper = ln.upper()
        digits_only = re.sub(r"\D", "", upper)
        if len(digits_only) < body.min_length:
            continue
        score = len(digits_only)
        if any(k in upper for k in ("TICKET", "TKT", "#", "NO.", "SERIAL")):
            score += 10
        m = _NUM_RE.search(upper)
        cand = _normalize(m.group(1)) if m else digits_only
        if score > best_score:
            best, best_score = cand, score

    conf = min(0.95, 0.5 + 0.05 * best_score) if best else 0.0
    return OcrResponse(ticket_number=best, confidence=round(conf, 2),
                       raw_lines=raw_lines[:20])
