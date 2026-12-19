import secrets
import datetime
import requests
from config import (
    BREVO_API_KEY, BREVO_SENDER_EMAIL, BREVO_SENDER_NAME,
    NETLIFY_VERIFY_URL, MAGIC_LINK_EXPIRY_MINUTES
)

def generate_magic_token():
    return secrets.token_urlsafe(32)

def send_magic_link(email, token, name=None):
    magic_url = f"{NETLIFY_VERIFY_URL}?token={token}"

    # Convert expiry minutes into a readable string (hours if clean, else minutes)
    if MAGIC_LINK_EXPIRY_MINUTES % 60 == 0:
        hours = MAGIC_LINK_EXPIRY_MINUTES // 60
        expiry_text = f"{hours} hour{'s' if hours != 1 else ''}"
    else:
        expiry_text = f"{MAGIC_LINK_EXPIRY_MINUTES} minutes"

    greeting = f"Hello {name}," if name else "Hello,"

    html_content = f"""
    <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto; background: #0A0A0A; color: #ffffff; padding: 32px; border-radius: 12px;">
        <div style="text-align: center; margin-bottom: 24px;">
            <h1 style="color: #E24B4A; font-size: 28px; margin: 0;">🐼 PandaMusic</h1>
        </div>
        <p style="color: #ffffff; font-size: 16px; margin-bottom: 4px;">{greeting}</p>
        <h2 style="font-size: 20px; margin-bottom: 8px;">Verify your email</h2>
        <p style="color: #888888; margin-bottom: 24px;">
            Click the button below to verify your email and activate your account. This link expires in {expiry_text}.
        </p>
        <div style="text-align: center; margin-bottom: 24px;">
            <a href="{magic_url}"
               style="background: #E24B4A; color: #ffffff; padding: 14px 32px;
                      border-radius: 8px; text-decoration: none; font-size: 16px;
                      font-weight: bold; display: inline-block;">
                Verify Email
            </a>
        </div>
        <p style="color: #555555; font-size: 13px; text-align: center;">
            If you didn't request this, just ignore this email.
        </p>
    </div>
    """

    payload = {
        "sender": {"name": BREVO_SENDER_NAME, "email": BREVO_SENDER_EMAIL},
        "to": [{"email": email}],
        "subject": "🐼 Verify your PandaMusic account",
        "htmlContent": html_content
    }

    headers = {
        "api-key": BREVO_API_KEY,
        "Content-Type": "application/json"
    }

    response = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        json=payload,
        headers=headers
    )

    if response.status_code not in (200, 201):
        raise Exception(f"Brevo error: {response.text}")

    return True

def get_expiry():
    return datetime.datetime.utcnow() + datetime.timedelta(minutes=MAGIC_LINK_EXPIRY_MINUTES)
