import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from sqlalchemy import text

from auth_api.database import engine


# ============================================================
# EMAIL
# ============================================================

def normalize_email(email: str) -> str:
    return email.strip().lower()


# ============================================================
# PASSWORDS
# ============================================================

def hash_password(password: str) -> str:
    password_bytes = password.encode("utf-8")

    hashed = bcrypt.hashpw(
        password_bytes,
        bcrypt.gensalt(rounds=12),
    )

    return hashed.decode("utf-8")


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"),
            stored_hash.encode("utf-8"),
        )
    except (ValueError, TypeError):
        return False


# ============================================================
# USERS
# ============================================================

def get_user_by_email(email: str):
    email = normalize_email(email)

    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT
                    id,
                    email,
                    password_hash,
                    full_name,
                    email_verified,
                    is_active,
                    created_at,
                    updated_at
                FROM users
                WHERE lower(email) = :email
                LIMIT 1
            """),
            {"email": email},
        )

        row = result.mappings().first()
        return dict(row) if row else None


def create_user(
    email: str,
    password: str,
    full_name: str = "",
):
    email = normalize_email(email)
    password_hash = hash_password(password)

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                INSERT INTO users (
                    email,
                    password_hash,
                    full_name,
                    email_verified,
                    is_active,
                    created_at,
                    updated_at
                )
                VALUES (
                    :email,
                    :password_hash,
                    :full_name,
                    FALSE,
                    TRUE,
                    NOW(),
                    NOW()
                )
                RETURNING id, email, full_name, email_verified, is_active
            """),
            {
                "email": email,
                "password_hash": password_hash,
                "full_name": full_name.strip() or None,
            },
        )

        row = result.mappings().one()
        return dict(row)


def activate_user(email: str):
    email = normalize_email(email)

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE users
                SET
                    email_verified = TRUE,
                    is_active = TRUE,
                    updated_at = NOW()
                WHERE lower(email) = :email
                RETURNING id, email, full_name, email_verified, is_active
            """),
            {"email": email},
        )

        row = result.mappings().first()
        return dict(row) if row else None


# ============================================================
# OTP CHALLENGES
# ============================================================

def store_otp_challenge(
    email: str,
    otp_hash: str,
    purpose: str,
    expiry_minutes: int = 5,
    max_attempts: int = 5,
):
    email = normalize_email(email)

    if purpose not in ("registration", "password_reset"):
        raise ValueError("Invalid OTP purpose")

    with engine.begin() as conn:

        # Consume outstanding challenges for this email and purpose.
        conn.execute(
            text("""
                UPDATE email_otp_challenges
                SET consumed_at = NOW()
                WHERE lower(email) = :email
                  AND purpose = :purpose
                  AND consumed_at IS NULL
            """),
            {
                "email": email,
                "purpose": purpose,
            },
        )

        result = conn.execute(
            text("""
                INSERT INTO email_otp_challenges (
                    email,
                    otp_hash,
                    purpose,
                    expires_at,
                    attempts,
                    max_attempts,
                    verified_at,
                    consumed_at,
                    created_at
                )
                VALUES (
                    :email,
                    :otp_hash,
                    :purpose,
                    NOW() + make_interval(mins => :expiry_minutes),
                    0,
                    :max_attempts,
                    NULL,
                    NULL,
                    NOW()
                )
                RETURNING id, email, purpose, expires_at
            """),
            {
                "email": email,
                "otp_hash": otp_hash,
                "purpose": purpose,
                "expiry_minutes": expiry_minutes,
                "max_attempts": max_attempts,
            },
        )

        return dict(result.mappings().one())


def verify_otp_challenge(
    email: str,
    otp_hash: str,
    purpose: str,
):
    email = normalize_email(email)

    with engine.begin() as conn:

        # Lock the latest challenge to prevent concurrent OTP attempts.
        result = conn.execute(
            text("""
                SELECT
                    id,
                    otp_hash,
                    attempts,
                    max_attempts,
                    expires_at,
                    verified_at,
                    consumed_at
                FROM email_otp_challenges
                WHERE lower(email) = :email
                  AND purpose = :purpose
                  AND consumed_at IS NULL
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                FOR UPDATE
            """),
            {
                "email": email,
                "purpose": purpose,
            },
        )

        challenge = result.mappings().first()

        if not challenge:
            return False

        if challenge["expires_at"] <= datetime.now(timezone.utc):
            return False

        if challenge["attempts"] >= challenge["max_attempts"]:
            return False

        # Increment attempts for every verification attempt.
        conn.execute(
            text("""
                UPDATE email_otp_challenges
                SET attempts = attempts + 1
                WHERE id = :id
            """),
            {"id": challenge["id"]},
        )

        if not hmac.compare_digest(
            challenge["otp_hash"],
            otp_hash,
        ):
            return False

        # Mark OTP as verified and consumed.
        conn.execute(
            text("""
                UPDATE email_otp_challenges
                SET
                    verified_at = NOW(),
                    consumed_at = NOW()
                WHERE id = :id
            """),
            {"id": challenge["id"]},
        )

        if purpose == "registration":
            conn.execute(
                text("""
                    UPDATE users
                    SET
                        email_verified = TRUE,
                        is_active = TRUE,
                        updated_at = NOW()
                    WHERE lower(email) = :email
                """),
                {"email": email},
            )

        return True


# ============================================================
# SESSIONS
# ============================================================

def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def create_session(
    user_id: int,
    token: str,
    duration_days: int = 7,
):
    token_hash = hash_session_token(token)

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                INSERT INTO user_sessions (
                    user_id,
                    token_hash,
                    created_at,
                    expires_at,
                    last_activity_at,
                    revoked_at
                )
                VALUES (
                    :user_id,
                    :token_hash,
                    NOW(),
                    NOW() + make_interval(days => :duration_days),
                    NOW(),
                    NULL
                )
                RETURNING id, user_id, expires_at
            """),
            {
                "user_id": user_id,
                "token_hash": token_hash,
                "duration_days": duration_days,
            },
        )

        return dict(result.mappings().one())


def validate_session(token: str):
    if not token:
        return None

    token_hash = hash_session_token(token)

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT
                    s.id AS session_id,
                    s.user_id,
                    s.expires_at,
                    u.email,
                    u.full_name,
                    u.email_verified,
                    u.is_active
                FROM user_sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = :token_hash
                  AND s.revoked_at IS NULL
                  AND s.expires_at > NOW()
                  AND u.is_active = TRUE
                LIMIT 1
                FOR UPDATE OF s
            """),
            {"token_hash": token_hash},
        )

        row = result.mappings().first()

        if not row:
            return None

        conn.execute(
            text("""
                UPDATE user_sessions
                SET last_activity_at = NOW()
                WHERE id = :session_id
            """),
            {"session_id": row["session_id"]},
        )

        return dict(row)


def revoke_session(token: str):
    if not token:
        return False

    token_hash = hash_session_token(token)

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE user_sessions
                SET revoked_at = NOW()
                WHERE token_hash = :token_hash
                  AND revoked_at IS NULL
            """),
            {"token_hash": token_hash},
        )

        return result.rowcount > 0


def revoke_all_user_sessions(user_id: int):
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE user_sessions
                SET revoked_at = NOW()
                WHERE user_id = :user_id
                  AND revoked_at IS NULL
            """),
            {"user_id": user_id},
        )

        return result.rowcount


# ============================================================
# LOGIN ATTEMPTS
# ============================================================

def record_login_attempt(
    email: str,
    successful: bool,
    ip_address: str = None,
):
    email = normalize_email(email)

    with engine.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO login_attempts (
                    email,
                    attempted_at,
                    successful,
                    ip_address
                )
                VALUES (
                    :email,
                    NOW(),
                    :successful,
                    CAST(:ip_address AS inet)
                )
            """),
            {
                "email": email,
                "successful": successful,
                "ip_address": ip_address,
            },
        )


def get_recent_failed_login_count(
    email: str,
    window_minutes: int = 15,
):
    email = normalize_email(email)

    with engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT COUNT(*)
                FROM login_attempts
                WHERE lower(email) = :email
                  AND successful = FALSE
                  AND attempted_at >=
                      NOW() - make_interval(mins => :window_minutes)
            """),
            {
                "email": email,
                "window_minutes": window_minutes,
            },
        )

        return result.scalar_one()


# ============================================================
# OTP HASHING
# ============================================================

def hash_otp(otp: str) -> str:
    secret = os.getenv("OTP_SECRET")

    if not secret:
        raise RuntimeError("OTP_SECRET is not configured")

    return hmac.new(
        secret.encode("utf-8"),
        otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
