from fastapi import APIRouter, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from app.core.db import supabase, settings

router = APIRouter()
templates = Jinja2Templates(directory="templates")

@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@router.post("/login")
def send_magic_link(request: Request, email: str = Form(...)):
    supabase.auth.sign_in_with_otp(
        {
            "email": email,
            "options": {
                "email_redirect_to": settings.AUTH_CALLBACK_URL
            }
        }
    )
    return templates.TemplateResponse("login_sent.html", {"request": request, "email": email})

@router.get("/auth/callback", response_class=HTMLResponse)
def auth_callback(request: Request):
    return templates.TemplateResponse("callback.html", {"request": request})

@router.post("/auth/session")
async def set_session(request: Request):
    body = await request.json()
    access_token = body.get("access_token")

    if not access_token:
        return JSONResponse({"error": "missing token"}, status_code=400)

    try:
        user_resp = supabase.auth.get_user(access_token)
        user = getattr(user_resp, "user", None) or user_resp.get("user")
        if not user:
            raise Exception("invalid token")
    except Exception:
        return JSONResponse({"error": "invalid token"}, status_code=401)

    response = JSONResponse({"ok": True})
    response.set_cookie(
        settings.ACCESS_COOKIE,
        access_token,
        httponly=True,
        samesite="lax",
        secure=False,
        max_age=60 * 60 * 24 * 7,
    )
    return response

@router.get("/logout")
def logout():
    resp = RedirectResponse("/login")
    resp.delete_cookie(settings.ACCESS_COOKIE)
    return resp
