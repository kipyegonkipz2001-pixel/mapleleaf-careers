import base64
import os
import random
import re
import smtplib
import string
from email.message import EmailMessage
from typing import Optional

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

RECEIVER_EMAIL = os.getenv("RECEIVER_EMAIL", "careersmapleleaf690@gmail.com")
SENDER_EMAIL = os.getenv("SENDER_EMAIL", "onboarding@resend.dev")
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "resend").strip().lower()
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()

GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
]
ALLOW_CREDENTIALS = "*" not in ALLOWED_ORIGINS

COUNTRY_CODE_PHONE_RE = re.compile(r"^\+[1-9][0-9]{0,3}[\s\-]?[0-9\s\-\(\)]{5,15}$")

app = FastAPI(title="MapleLeaf Careers API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _clean_header(value: str) -> str:
    return re.sub(r"[\r\n]+", " ", value).strip()


def generate_reference_id() -> str:
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"MLC-APP-{suffix}"


def send_application_email(
    ref_id: str,
    full_name: str,
    email: str,
    phone: str,
    role: str,
    province: str,
    status_in_canada: str,
    start_date: str,
    shift_preference: str,
    cover_note: str,
    resume_bytes: Optional[bytes],
    resume_filename: Optional[str],
    resume_content_type: Optional[str],
) -> None:
    subject = (
        f"[{_clean_header(ref_id)}] New Application: "
        f"{_clean_header(role)} - {_clean_header(full_name)}"
    )
    body = f"""New Job Application — MapleLeaf Careers Inc.
Reference ID: {ref_id}

--- Applicant Details ---
Full Name: {full_name}
Email: {email}
Phone: {phone}
Status in Canada: {status_in_canada}

--- Role & Preferences ---
Position: {role}
Preferred Province: {province}
Earliest Start Date: {start_date or "Not specified"}
Shift Preference: {shift_preference}

--- Cover Note ---
{cover_note or "No additional note provided."}
"""

    if EMAIL_PROVIDER == "resend":
        if not RESEND_API_KEY or RESEND_API_KEY == "re_replace_with_your_key":
            raise HTTPException(
                status_code=500,
                detail="RESEND_API_KEY is not configured with a valid key on the server.",
            )
        payload: dict = {
            "from": _clean_header(SENDER_EMAIL),
            "to": [_clean_header(RECEIVER_EMAIL)],
            "reply_to": _clean_header(email),
            "subject": subject,
            "text": body,
        }
        if resume_bytes and resume_filename:
            safe_filename = os.path.basename(_clean_header(resume_filename)) or "resume"
            payload["attachments"] = [
                {
                    "filename": safe_filename,
                    "content": base64.b64encode(resume_bytes).decode("ascii"),
                }
            ]
        resp = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {RESEND_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=20.0,
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Resend API {resp.status_code}: {resp.text}")
        return

    clean_password = "".join(GMAIL_APP_PASSWORD.split())
    if not clean_password:
        raise HTTPException(
            status_code=500,
            detail="GMAIL_APP_PASSWORD is not configured on the server.",
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = _clean_header(SENDER_EMAIL)
    msg["To"] = _clean_header(RECEIVER_EMAIL)
    msg["Reply-To"] = _clean_header(email)
    msg.set_content(body)

    if resume_bytes and resume_filename:
        maintype, subtype = ("application", "octet-stream")
        if resume_content_type and "/" in resume_content_type:
            maintype, subtype = resume_content_type.split("/", 1)
        safe_filename = os.path.basename(_clean_header(resume_filename)) or "resume"
        msg.add_attachment(
            resume_bytes,
            maintype=maintype,
            subtype=subtype,
            filename=safe_filename,
        )

    if SMTP_PORT == 465:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=20) as smtp:
            smtp.login(SENDER_EMAIL, clean_password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
            smtp.login(SENDER_EMAIL, clean_password)
            smtp.send_message(msg)


@app.get("/")
def health_check():
    return {
        "status": "ok",
        "service": "MapleLeaf Careers API",
        "email_provider": EMAIL_PROVIDER,
    }


@app.post("/api/apply")
async def submit_application(
    full_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    role: str = Form(...),
    province: str = Form(...),
    status_in_canada: str = Form(...),
    start_date: str = Form(""),
    shift_preference: str = Form("Flexible"),
    cover_note: str = Form(""),
    resume: Optional[UploadFile] = File(None),
):
    if not COUNTRY_CODE_PHONE_RE.match(phone.strip()):
        raise HTTPException(
            status_code=400,
            detail="Phone number must start with a valid country code (e.g., +254 712 345 678).",
        )

    resume_bytes = None
    resume_filename = None
    resume_content_type = None

    if resume and resume.filename:
        resume_bytes = await resume.read()
        if len(resume_bytes) > 5 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Resume exceeds 5 MB limit.")
        resume_filename = resume.filename
        resume_content_type = resume.content_type

    ref_id = generate_reference_id()

    try:
        send_application_email(
            ref_id=ref_id,
            full_name=full_name,
            email=email,
            phone=phone,
            role=role,
            province=province,
            status_in_canada=status_in_canada,
            start_date=start_date,
            shift_preference=shift_preference,
            cover_note=cover_note,
            resume_bytes=resume_bytes,
            resume_filename=resume_filename,
            resume_content_type=resume_content_type,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Email delivery failed: {exc}")

    return {
        "success": True,
        "reference_id": ref_id,
        "message": f"Application sent to {RECEIVER_EMAIL}",
    }