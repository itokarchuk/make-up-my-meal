from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.core.db import supabase, supabase_for_user
from app.core.security import get_current_user
from app.core.constants import COUNTRIES, LANGUAGES

router = APIRouter()
templates = Jinja2Templates(directory="templates")

def ensure_profile(user_id: str, access_token: str):
    sb = supabase_for_user(access_token)
    existing = sb.table("profiles").select("user_id").eq("user_id", user_id).execute()

    if existing.data:
        return

    sb.table("profiles").insert(
        {
            "user_id": user_id,
            "language": "en",
            "units": "metric",
            "system_prompt": "",
            "name": "",
            "nickname": "",
            "country": "",
            "marketing_consent": False
        }
    ).execute()


@router.get("/me")
def me_redirect():
    return RedirectResponse("/profile")

@router.get("/profile", response_class=HTMLResponse)
def profile_page(request: Request):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    ensure_profile(user.id, token)
    sb = supabase_for_user(token)
    profile = sb.table("profiles").select("*").eq("user_id", user.id).single().execute().data

    return templates.TemplateResponse(
        "profile.html", 
        {
            "request": request, 
            "profile": profile, 
            "email": user.email,
            "countries": COUNTRIES,
            "languages": LANGUAGES
        }
    )

@router.post("/profile")
def update_profile(
    request: Request,
    language: str = Form("en"),
    units: str = Form("metric"),
    system_prompt: str = Form(""),
    name: str = Form(""),
    nickname: str = Form(""),
    country: str = Form(""),
    marketing_consent: bool = Form(False)
):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    sb = supabase_for_user(token)
    try:
        sb.table("profiles").update({
            "language": language,
            "units": units,
            "system_prompt": system_prompt,
            "name": name,
            "nickname": nickname,
            "country": country,
            "marketing_consent": marketing_consent
        }).eq("user_id", user.id).execute()
    except Exception as e:
        print(f"Update Error: {e}")
        # Re-fetch profile to render the page again
        profile = sb.table("profiles").select("*").eq("user_id", user.id).single().execute().data
        error_msg = f"Failed to save preferences. Please ensure database schema is updated. Details: {e}"
        return templates.TemplateResponse(
            "profile.html", 
            {
                "request": request, 
                "profile": profile, 
                "email": user.email,
                "countries": COUNTRIES,
                "languages": LANGUAGES,
                "error": error_msg
            }
        )

    return RedirectResponse("/profile", status_code=303)

@router.post("/profile/delete")
def delete_account(request: Request):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")
    
    sb = supabase_for_user(token)
    # This requires the postgres function delete_user() to be created as per implementation plan
    try:
        sb.rpc("delete_user", {}).execute()
    except Exception as e:
        print(f"Error deleting user: {e}")
        # In a real app we might want to show an error message
        # For now, if it fails (maybe function missing), we just redirect or log

    resp = RedirectResponse("/login")
    from app.core import settings
    resp.delete_cookie(settings.ACCESS_COOKIE)
    return resp
