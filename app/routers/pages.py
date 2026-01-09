from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.routers.profile import get_current_user # Re-use or move helper to core?
# Moving get_current_user to a dependency module would be better, but for now importing from profile (where I just defined it) is messy.
# I should move get_current_user to app/core/auth_deps.py or app/core/security.py.
# For this step, I'll temporarily duplicate or just put it in core/db.py? No, db is for db.
# Let's create `app/core/security.py`.

router = APIRouter()
templates = Jinja2Templates(directory="templates")

# Import lazily or fix structure in next step. For now, I will create app/core/security.py to hold get_current_user.

@router.get("/", response_class=HTMLResponse)
def root(request: Request):
    # Need get_current_user. 
    # I'll rely on the upcoming security module
    from app.core.security import get_current_user
    user, _ = get_current_user(request)
    # Allow guests
    return templates.TemplateResponse("home.html", {"request": request, "user": user})

@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request):
    return templates.TemplateResponse("about.html", {"request": request})

@router.get("/terms", response_class=HTMLResponse)
def terms_page(request: Request):
    return templates.TemplateResponse("terms.html", {"request": request})

@router.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request):
    return templates.TemplateResponse("privacy.html", {"request": request})
