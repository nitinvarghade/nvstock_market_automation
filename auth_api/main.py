
import re
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from auth_api.auth_db import (
    create_session,
    create_user,
    generate_session_token,
    get_recent_failed_login_count,
    get_user_by_email,
    record_login_attempt,
    revoke_session,
    validate_session,
    verify_password,
)

app = FastAPI(
    title="NVStock Authentication API",
    version="1.0.0",
)

SESSION_COOKIE = "nvstock_session"
SESSION_DURATION_DAYS = 7
SESSION_MAX_AGE = 7 * 24 * 60 * 60

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_WINDOW_MINUTES = 15


class RegisterRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=72)
    full_name: Optional[str] = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=72)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def valid_email(email: str) -> bool:
    return bool(
        re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
            r"@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+",
            email,
        )
    )


def client_ip(request: Request):
    if request.client:
        return request.client.host
    return None


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "nvstock-auth-api",
    }


@app.get("/")
def root():
    return {"message": "NVStock Authentication API"}


@app.get("/login", response_class=HTMLResponse)
def login_page():
    return HTMLResponse("""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>NVStock | Secure Login</title>
    <style>
        * { box-sizing: border-box; }
        body {
            margin: 0;
            min-height: 100vh;
            display: flex;
            align-items: center;
            justify-content: center;
            background: #101827;
            color: #f8fafc;
            font-family: Arial, sans-serif;
        }
        .login-card {
            width: min(420px, 92%);
            padding: 36px;
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 16px;
            box-shadow: 0 20px 50px rgba(0,0,0,.3);
        }
        h1 { margin: 0 0 8px; font-size: 28px; }
        .subtitle { color: #94a3b8; margin-bottom: 28px; }
        label { display: block; margin: 18px 0 8px; }
        input {
            width: 100%;
            padding: 13px;
            border: 1px solid #475569;
            border-radius: 8px;
            background: #0f172a;
            color: white;
            font-size: 15px;
        }
        button {
            width: 100%;
            margin-top: 24px;
            padding: 14px;
            border: 0;
            border-radius: 8px;
            background: #2563eb;
            color: white;
            font-size: 16px;
            font-weight: bold;
            cursor: pointer;
        }
        button:disabled { opacity: .6; cursor: wait; }
        #error {
            color: #fca5a5;
            margin-top: 16px;
            min-height: 20px;
        }
        .footer {
            margin-top: 24px;
            color: #94a3b8;
            font-size: 12px;
            text-align: center;
        }
    </style>
</head>
<body>
    <main class="login-card">
        <h1>NVStock</h1>
        <div class="subtitle">Indian Stock Analyzer</div>

        <form id="loginForm">
            <label for="email">Email address</label>
            <input id="email" type="email"
                   autocomplete="username" required>

            <label for="password">Password</label>
            <input id="password" type="password"
                   autocomplete="current-password" required>

            <button id="loginButton" type="submit">
                Sign in
            </button>
            <div id="error" role="alert"></div>
        </form>

        <div class="footer">
            Authorized users only. Contact the administrator for access.
        </div>
    </main>

    <script>
        const form = document.getElementById("loginForm");
        const button = document.getElementById("loginButton");
        const errorBox = document.getElementById("error");

        form.addEventListener("submit", async (event) => {
            event.preventDefault();
            errorBox.textContent = "";
            button.disabled = true;
            button.textContent = "Signing in...";

            try {
                const response = await fetch("/auth/login", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    credentials: "same-origin",
                    body: JSON.stringify({
                        email: document.getElementById("email").value,
                        password: document.getElementById("password").value
                    })
                });

                const result = await response.json();

                if (!response.ok) {
                    errorBox.textContent =
                        result.detail || "Login failed. Please try again.";
                    return;
                }

                window.location.replace("/");
            } catch (error) {
                errorBox.textContent =
                    "Unable to connect. Please try again.";
            } finally {
                button.disabled = false;
                button.textContent = "Sign in";
            }
        });
    </script>
</body>
</html>
    """)

@app.post("/auth/register")
def register(payload: RegisterRequest):
    raise HTTPException(
        status_code=403,
        detail="Public registration is disabled. Please contact the administrator.",
    )

@app.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
):

    email = normalize_email(payload.email)

    if not valid_email(email):
        raise HTTPException(401, "Invalid email or password.")

    failed_count = get_recent_failed_login_count(
        email,
        window_minutes=LOCKOUT_WINDOW_MINUTES,
    )

    if failed_count >= MAX_FAILED_ATTEMPTS:
        raise HTTPException(
            429,
            "Too many failed attempts. Try again later.",
        )

    user = get_user_by_email(email)

    password_ok = (
        user is not None
        and user["is_active"]
        and verify_password(
            payload.password,
            user["password_hash"],
        )
    )

    if not password_ok:
        record_login_attempt(
            email=email,
            successful=False,
            ip_address=client_ip(request),
        )

        raise HTTPException(401, "Invalid email or password.")

    record_login_attempt(
        email=email,
        successful=True,
        ip_address=client_ip(request),
    )

    token = generate_session_token()

    create_session(
        user_id=user["id"],
        token=token,
        duration_days=SESSION_DURATION_DAYS,
    )

    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )

    return {
        "message": "Login successful.",
        "user": {
            "id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "email_verified": user["email_verified"],
        },
    }


@app.get("/auth/me")
def current_user(request: Request):

    token = request.cookies.get(SESSION_COOKIE)
    user = validate_session(token)

    if not user:
        raise HTTPException(
            401,
            "Not authenticated or session expired.",
        )

    return {
        "authenticated": True,
        "user": {
            "id": user["user_id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "email_verified": user["email_verified"],
        },
    }


@app.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
):

    token = request.cookies.get(SESSION_COOKIE)

    if token:
        revoke_session(token)

    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )

    return {"message": "Logged out successfully."}

@app.get("/logout")
def browser_logout(
    request: Request,
):
    token = request.cookies.get(SESSION_COOKIE)

    if token:
        revoke_session(token)

    response = RedirectResponse(
        url="/login",
        status_code=303,
    )

    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )

    return response
