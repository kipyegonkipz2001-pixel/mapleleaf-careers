import base64
import os
from pathlib import Path
import re
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import httpx

app = FastAPI(title="MapleLeaf Careers Inc. API")

raw_origins = os.getenv("ALLOWED_ORIGINS", "")
allowed_origins = [o.strip().rstrip("/") for o in raw_origins.split(",") if o.strip()]
if allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["POST", "GET", "OPTIONS"],
        allow_headers=["*"],
    )

FRONTEND_INDEX = Path(__file__).resolve().parent.parent / "index.html"
MAX_RESUME_BYTES = 5 * 1024 * 1024
PHONE_REGEX = re.compile(r"^\+[1-9][0-9]{0,3}[\s\-]?[0-9\s\-\(\)]{5,15}$")


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "mapleleaf-careers"}


@app.get("/", include_in_schema=False)
def serve_portal():
    if not FRONTEND_INDEX.exists():
        raise HTTPException(status_code=404, detail="index.html not found")
    return FileResponse(FRONTEND_INDEX, media_type="text/html")


@app.post("/api/apply")
async def submit_application(
    full_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    role: str = Form(...),
    province: str = Form(...),
    status_in_canada: str = Form(...),
    start_date: Optional[str] = Form(""),
    shift_preference: Optional[str] = Form("Flexible"),
    cover_note: Optional[str] = Form(""),
    resume: Optional[UploadFile] = File(None),
):
    if not PHONE_REGEX.match(phone.strip()):
        raise HTTPException(
            status_code=400,
            detail="Phone number must start with + and a country code (e.g., +254 712 345 678).",
        )

    api_key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("SENDER_EMAIL", "onboarding@resend.dev").strip()
    receiver = os.getenv("RECEIVER_EMAIL", "careersmapleleaf690@gmail.com").strip()

    if not api_key:
        raise HTTPException(status_code=500, detail="RESEND_API_KEY is not configured")

    text_body = (
        f"New MapleLeaf Careers Inc. Application\n\n"
        f"Full Name: {full_name.strip()}\n"
        f"Email: {email.strip()}\n"
        f"Phone: {phone.strip()}\n"
        f"Role: {role.strip()}\n"
        f"Preferred Province: {province.strip()}\n"
        f"Status in Canada: {status_in_canada.strip()}\n"
        f"Earliest Start Date: {start_date or 'Not specified'}\n"
        f"Shift Preference: {shift_preference or 'Flexible'}\n\n"
        f"Cover Note:\n{cover_note.strip() or 'None provided'}"
    )

    resend_payload = {
        "from": sender,
        "to": [receiver],
        "reply_to": email.strip(),
        "subject": f"Job Application: {full_name.strip()} — {role.strip()}",
        "text": text_body,
    }

    if resume and resume.filename:
        file_bytes = await resume.read()
        if len(file_bytes) > MAX_RESUME_BYTES:
            raise HTTPException(status_code=400, detail="Resume exceeds 5 MB limit.")
        resend_payload["attachments"] = [
            {
                "filename": resume.filename,
                "content": base64.b64encode(file_bytes).decode("ascii"),
            }
        ]

    async with httpx.AsyncClient(timeout=25.0) as client:
        response = await client.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=resend_payload,
        )

    if response.status_code >= 400:
        raise HTTPException(
            status_code=502,
            detail=f"Resend delivery failed ({response.status_code}): {response.text}",
        )

    return {"ok": True, "message": "Application submitted successfully!"}