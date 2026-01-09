import os
import uuid
import shutil
from fastapi import APIRouter, Request, Form, File, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from app.core.db import supabase, supabase_for_user
from app.core.security import get_current_user
from app.services.llm import parse_recipe, modify_recipe, translate_recipe_to_language
from app.routers.profile import ensure_profile
from datetime import datetime
from app.core.constants import LANGUAGES

router = APIRouter()
templates = Jinja2Templates(directory="templates")

def format_amount(val):
    """
    Format ingredient amounts:
    - No decimals if integer (71.0 -> 71)
    - Max 1 decimal if float (0.5 -> 0.5, 0.52 -> 0.5)
    """
    if val is None: return ""
    try:
        f = float(val)
        rounded = round(f, 1)
        if rounded % 1 == 0:
            return int(rounded)
        return rounded
    except:
        return val

templates.env.filters["format_amount"] = format_amount

def _get_lang_name(code: str) -> str:
    """Helper to resolve 'uk'/'ua' -> 'Ukrainian', 'en' -> 'English'"""
    if not code: return "English"
    code = code.lower()
    
    # Specific Overrides
    if code == "uk": return "Ukrainian" # Fix legacy code confusion with UK (United Kingdom)
    if code == "ua": return "Ukrainian"

    for l in LANGUAGES:
        if l["code"] == code:
            return l["name"]
    return code # Fallback to code if not found

@router.get("/recipes", response_class=HTMLResponse)
def list_recipes(request: Request):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    sb = supabase_for_user(token)

    recipes = (
        sb.table("recipes")
        .select("id,title,created_at,recipe_variations(created_at, data)")
        .order("created_at", desc=True)
        .execute()
        .data
    )
    
    for r in recipes:
        # Date Formatting
        try:
            dt_str = r['created_at'].split('.')[0].replace('T', ' ')
            dt = datetime.fromisoformat(dt_str)
            r['display_date'] = dt.strftime('%d %b %Y') 
        except:
            r['display_date'] = r['created_at'][:10]

        variations = r.get("recipe_variations", [])
        variations.sort(key=lambda x: x.get("created_at", ""), reverse=False) # Oldest first
        
        image_url = None
        # Find ANY variation with an image
        for v in variations:
            img = v.get("data", {}).get("image_url")
            if img:
                image_url = img
                break
        
        r["image_url"] = image_url

    return templates.TemplateResponse("recipes.html", {"request": request, "recipes": recipes})

@router.post("/api/generate")
async def api_generate_recipe(request: Request):
    user, token = get_current_user(request)
    # Allow guests to generate, but use defaults if no user
    
    data = await request.json()
    text = data.get("text")
    if not text:
        return JSONResponse({"error": "No text provided"}, status_code=400)

    # Defaults
    profile_data = {
        "language": "en",
        "units": "original",
        "system_prompt": "",
        "country": None
    }

    if user:
        ensure_profile(user.id, token)
        sb = supabase_for_user(token)
        try:
            fetched = sb.table("profiles").select("language, country, units, system_prompt").eq("user_id", user.id).single().execute().data
            if fetched:
                profile_data.update(fetched)
        except Exception:
            pass # Use defaults
    
    # Resolve language code to full name
    lang_name = _get_lang_name(profile_data["language"])

    try:
        parsed = parse_recipe(
            text,
            language=lang_name,
            units=profile_data["units"],
            system_prompt=profile_data["system_prompt"],
            country=profile_data["country"],
        )
        if parsed.get("type") == "recipe" and parsed.get("recipe"):
            parsed["recipe"]["original_text"] = text
        return JSONResponse(parsed)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

@router.post("/api/recipes")
async def api_save_recipe(request: Request):
    user, token = get_current_user(request)
    if not user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)
    
    data = await request.json()
    recipe_data = data.get("recipe")
    
    if not recipe_data:
        return JSONResponse({"error": "No recipe data"}, status_code=400)
    
    title = recipe_data.get("name", "Untitled Recipe")
    sb = supabase_for_user(token)
    
    r_insert = sb.table("recipes").insert({
        "user_id": user.id,
        "title": title,
        "original_text": recipe_data.get("original_text", "Generated via Chat"), 
    }).execute()
    
    if not r_insert.data:
        return JSONResponse({"error": "Failed to create recipe"}, status_code=500)
        
    recipe_id = r_insert.data[0]["id"]
    sb.table("recipe_variations").insert({
        "recipe_id": recipe_id,
        "user_id": user.id,
        "name": f"{title} (Original)",
        "instruction": "Initial generation",
        "data": recipe_data
    }).execute()
    
    return JSONResponse({"id": recipe_id})

@router.post("/recipes/{recipe_id}/image")
async def upload_recipe_image(recipe_id: str, request: Request, file: UploadFile = File(...)):
    user, token = get_current_user(request)
    if not user:
        return JSONResponse({"error": "Unauthorized"}, status_code=401)

    sb = supabase_for_user(token)
    if not file.content_type.startswith("image/"):
        return JSONResponse({"error": "Invalid file type"}, status_code=400)

    filename = f"{uuid.uuid4()}.jpg"
    # Ensure static/uploads exists? It should. Using relative path from CWD (root)
    file_path = os.path.join("static/uploads", filename)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    return_url = f"/static/uploads/{filename}"

    # Update ALL variations for this recipe to share the image
    # First, get all variation IDs
    all_vars = sb.table("recipe_variations").select("id, data").eq("recipe_id", recipe_id).execute().data
    
    for var in all_vars:
        data_json = var.get("data", {})
        data_json["image_url"] = return_url
        sb.table("recipe_variations").update({"data": data_json}).eq("id", var["id"]).execute()

    return JSONResponse({"url": return_url})

@router.get("/recipes/{recipe_id}", response_class=HTMLResponse)
def recipe_detail(recipe_id: str, request: Request, variation_id: str = None):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    sb = supabase_for_user(token)
    recipe = sb.table("recipes").select("*").eq("id", recipe_id).single().execute().data
    variations = sb.table("recipe_variations").select("id, name,instruction,created_at,data").eq("recipe_id", recipe_id).order("created_at").execute().data
    
    current_variation = None
    if variations:
        if variation_id:
            matches = [v for v in variations if v['id'] == variation_id]
            if matches: current_variation = matches[0]
        if not current_variation:
             # Default to the FIRST one (Original)
             current_variation = variations[0]

    # Image Fallback Logic:
    # If the current variation has no image, try to find one from other variations
    # This ensures "Shared Image" behavior even for older data.
    if current_variation:
        current_data = current_variation.get("data", {})
        if not current_data.get("image_url"):
            # Find first variation with an image
            for v in variations:
                v_data = v.get("data", {})
                if v_data.get("image_url"):
                    current_data["image_url"] = v_data["image_url"]
                    # Update the object in memory so the template sees it
                    current_variation["data"] = current_data
                    break

    return templates.TemplateResponse("recipe_detail.html", {
        "request": request, 
        "recipe": recipe, 
        "variations": variations,
        "current_variation": current_variation
    })

@router.post("/recipes/{recipe_id}/variations")
def create_variation(
    recipe_id: str,
    request: Request,
    name: str = Form(...),
    instruction: str = Form(...)
):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    sb = supabase_for_user(token)
    sb = supabase_for_user(token)
    profile = sb.table("profiles").select("units, system_prompt, language").eq("user_id", user.id).single().execute().data
    units = profile.get("units", "metric")
    system_prompt = profile.get("system_prompt", "")
    language = profile.get("language", "en")

    base_variation = sb.table("recipe_variations").select("data").eq("recipe_id", recipe_id).order("created_at", desc=True).limit(1).execute().data

    if not base_variation:
        variation_data = {"status": "unparsed", "error": "No base variation found"}
    else:
        base_json = base_variation[0].get("data", {})
        try:
            variation_data = modify_recipe(
                base_json,
                language=language,
                units=units,
                system_prompt=system_prompt,
                instruction=instruction,
            )
               
        except Exception as e:
            variation_data = {"status": "unparsed", "error": str(e)[:400]}

    r_ins = sb.table("recipe_variations").insert(
        {
            "recipe_id": recipe_id,
            "user_id": user.id,
            "name": name,
            "instruction": instruction,
            "data": variation_data,
        }
    ).execute()
    
    new_id = r_ins.data[0]['id']
    return RedirectResponse(f"/recipes/{recipe_id}?variation_id={new_id}", status_code=303)

@router.post("/recipes/{recipe_id}/variations/{variation_id}/delete")
async def delete_variation(recipe_id: str, variation_id: str, request: Request):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    sb = supabase_for_user(token)
    
    # 1. Delete the specific variation
    sb.table("recipe_variations").delete().eq("id", variation_id).eq("recipe_id", recipe_id).execute()
    
    # 2. Check if any variations remain
    remaining = sb.table("recipe_variations").select("id").eq("recipe_id", recipe_id).execute().data
    
    if not remaining:
        # If no variations left, delete the parent recipe
        sb.table("recipes").delete().eq("id", recipe_id).execute()
        return RedirectResponse("/recipes", status_code=303)
    else:
        # Redirect back to the recipe detail (will load default/first variation)
        return RedirectResponse(f"/recipes/{recipe_id}", status_code=303)

@router.get("/recipes/{recipe_id}/delete")
def delete_recipe(recipe_id: str, request: Request):
    user, token = get_current_user(request)
    if not user:
        return RedirectResponse("/login")

    sb = supabase_for_user(token)
    sb.table("recipes").delete().eq("id", recipe_id).execute()
    return RedirectResponse("/recipes", status_code=303)
