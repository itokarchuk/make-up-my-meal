from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.routers import auth, pages, profile, recipes

app = FastAPI()

app.mount("/static", StaticFiles(directory="static"), name="static")

# Include Routers
app.include_router(auth.router)
app.include_router(pages.router)
app.include_router(profile.router)
app.include_router(recipes.router)

# No root route here as it's in pages.router ("/")
