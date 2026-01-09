from fastapi import Request
from app.core.db import supabase, settings

def get_current_user(request: Request):
    token = request.cookies.get(settings.ACCESS_COOKIE)
    if not token:
        return None, None

    try:
        user_resp = supabase.auth.get_user(token)
        user = getattr(user_resp, "user", None) or user_resp.get("user")
        return user, token
    except Exception:
        return None, None
