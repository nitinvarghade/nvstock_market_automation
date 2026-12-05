import os
import smtplib
import ssl
from email.message import EmailMessage

from dotenv import load_dotenv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def send_otp_email(email: str, otp: str, purpose: str):
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_username = os.getenv("SMTP_USERNAME")
    smtp_password = os.getenv("SMTP_PASSWORD")
    smtp_sender = os.getenv("SMTP_SENDER")
    smtp_timeout = int(os.getenv("SMTP_TIMEOUT", "15"))

    required = {
        "SMTP_HOST": smtp_host,
        "SMTP_USERNAME": smtp_username,
        "SMTP_PASSWORD": smtp_password,
        "SMTP_SENDER": smtp_sender,
    }

    missing = [
        key for key, value in required.items()
        if not value
    ]

    if missing:
        raise RuntimeError(
            "Missing SMTP configuration: " + ", ".join(missing)
        )

    if purpose == "registration":
        subject = "NVStock Analyzer - Verify your email"
        heading = "Verify your email address"
        description = "Use the following OTP to complete your NVStock Analyzer registration."
    elif purpose == "password_reset":
        subject = "NVStock Analyzer - Password reset"
        heading = "Reset your password"
        description = "Use the following OTP to reset your NVStock Analyzer password."
    else:
        raise ValueError("Invalid email purpose")

    message = EmailMessage()
    message["From"] = smtp_sender
    message["To"] = email
    message["Subject"] = subject

    message.set_content(
        f"""
{heading}

{description}

Your OTP is: {otp}

This OTP expires in 5 minutes.

If you did not request this, please ignore this email.

NVStock Analyzer
"""
    )

    message.add_alternative(
        f"""
        <html>
        <body style="font-family:Arial,sans-serif;color:#222;">
            <h2>{heading}</h2>
            <p>{description}</p>
            <div style="font-size:28px;font-weight:bold;
                        letter-spacing:6px;padding:20px;">
                {otp}
            </div>
            <p>This OTP expires in <b>5 minutes</b>.</p>
            <p>If you did not request this, please ignore this email.</p>
            <hr>
            <p>NVStock Analyzer</p>
        </body>
        </html>
        """,
        subtype="html",
    )

    context = ssl.create_default_context()

    with smtplib.SMTP(
        smtp_host,
        smtp_port,
        timeout=smtp_timeout,
    ) as smtp:
        smtp.ehlo()
        smtp.starttls(context=context)
        smtp.ehlo()
        smtp.login(smtp_username, smtp_password)
        smtp.send_message(message)

    return True
