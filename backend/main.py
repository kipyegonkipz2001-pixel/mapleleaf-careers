import os
from pathlib import Path
import re
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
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
    return {
        "status": "ok",
        "service": "mapleleaf-careers",
        "telegram_configured": bool(
            os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
            and os.getenv("TELEGRAM_CHAT_ID", "").strip()
        ),
    }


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
    province: str = Form(""),
    status_in_canada: str = Form(""),
    start_date: str = Form(""),
    shift_preference: str = Form(""),
    cover_note: str = Form(""),
    resume: Optional[UploadFile] = File(default=None),
):
    phone_clean = phone.strip()
    if not PHONE_REGEX.match(phone_clean):
        raise HTTPException(
            status_code=422,
            detail="Phone number must start with + and a country code.",
        )

    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not bot_token or not chat_id:
        raise HTTPException(
            status_code=500,
            detail="TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not configured",
        )

    message = (
        "New MapleLeaf Careers Application\n"
        f"Name: {full_name.strip()}\n"
        f"Email: {email.strip()}\n"
        f"Phone: {phone_clean}\n"
        f"Role: {role.strip()}\n"
        f"Province: {province.strip() or 'N/A'}\n"
        f"Status: {status_in_canada.strip() or 'N/A'}\n"
        f"Start Date: {start_date.strip() or 'N/A'}\n"
        f"Shift: {shift_preference.strip() or 'N/A'}\n"
        f"Cover Note: {cover_note.strip() or 'N/A'}"
    )

    tg_base = f"https://api.telegram.org/bot{bot_token}"
    async with httpx.AsyncClient(timeout=30.0) as client:
        msg_resp = await client.post(
            f"{tg_base}/sendMessage",
            json={"chat_id": chat_id, "text": message},
        )
        if msg_resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Telegram sendMessage failed ({msg_resp.status_code}): {msg_resp.text}",
            )

        if resume and resume.filename:
            content = await resume.read()
            if len(content) > MAX_RESUME_BYTES:
                raise HTTPException(status_code=413, detail="Resume exceeds 5 MB limit")
            doc_resp = await client.post(
                f"{tg_base}/sendDocument",
                data={"chat_id": chat_id, "caption": f"Resume: {full_name.strip()} ({role.strip()})"},
                files={"document": (resume.filename, content)},
            )
            if doc_resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Telegram sendDocument failed ({doc_resp.status_code}): {doc_resp.text}",
                )

    return {"ok": True, "delivery": "telegram"}
