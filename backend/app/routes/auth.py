import hashlib

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .. import database
from ..auth import authenticate_password, get_current_user, hash_password, issue_session, verify_password
from ..schemas import AccountCreate, AccountLogin, EmailUpdate, PasswordUpdate, SessionResponse, UserSettings

router = APIRouter(prefix="/auth")
_bearer = HTTPBearer(auto_error=False)


def _session_response(user):
    return {
        "access_token": issue_session(user["id"]),
        "token_type": "bearer",
        "user": {"id": user["id"], "email": user["email"]},
    }


@router.post("/register", response_model=SessionResponse, status_code=201)
def register(request: AccountCreate):
    if database.get_user_by_email(request.email):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    try:
        user = database.create_user(request.email, hash_password(request.password))
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
        raise
    return _session_response(user)


@router.post("/login", response_model=SessionResponse)
def login(request: AccountLogin):
    user = authenticate_password(request.email.strip().lower(), request.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return _session_response(user)


@router.get("/me")
def me(user=Depends(get_current_user)):
    return {
        "id": user["id"],
        "email": user["email"],
        "settings": database.get_user_settings(user["id"]),
    }


@router.put("/me/email")
def update_email(request: EmailUpdate, user=Depends(get_current_user)):
    stored_user = database.get_user_by_email(user["email"])
    if not stored_user or not verify_password(request.current_password, stored_user["password_hash"]):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    if database.get_user_by_email(request.email) and request.email.casefold() != user["email"].casefold():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    try:
        with database.get_conn() as conn:
            conn.execute("UPDATE users SET email=? WHERE id=?", (request.email, user["id"]))
            conn.commit()
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="An account with this email already exists.") from exc
        raise
    return {"id": user["id"], "email": request.email}


@router.put("/me/password", status_code=204)
def update_password(request: PasswordUpdate, user=Depends(get_current_user)):
    stored_user = database.get_user_by_email(user["email"])
    if not stored_user or not verify_password(request.current_password, stored_user["password_hash"]):
        raise HTTPException(status_code=401, detail="Current password is incorrect.")
    with database.get_conn() as conn:
        conn.execute(
            "UPDATE users SET password_hash=? WHERE id=?",
            (hash_password(request.new_password), user["id"]),
        )
        conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user["id"],))
        conn.commit()
    return Response(status_code=204)


@router.post("/logout", status_code=204)
def logout(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Please sign in to continue.")
    database.delete_auth_session(
        hashlib.sha256(credentials.credentials.encode("ascii", errors="ignore")).hexdigest()
    )
    return Response(status_code=204)


@router.get("/settings", response_model=UserSettings)
def get_settings(user=Depends(get_current_user)):
    return database.get_user_settings(user["id"])


@router.put("/settings", response_model=UserSettings)
def update_settings(settings: UserSettings, user=Depends(get_current_user)):
    return database.update_user_settings(user["id"], settings.model_dump())


@router.get("/export")
def export_data(user=Depends(get_current_user)):
    return {
        "account": {"email": user["email"], "created_at": user["created_at"]},
        **database.export_user_data(user["id"]),
    }


@router.delete("/history", status_code=204)
def delete_history(user=Depends(get_current_user)):
    database.clear_user_history(user["id"])
    return Response(status_code=204)


@router.delete("/account", status_code=204)
def delete_account(user=Depends(get_current_user)):
    database.delete_user_data(user["id"])
    return Response(status_code=204)
