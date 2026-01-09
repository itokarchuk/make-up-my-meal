import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")
    SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:8010")
    AUTH_CALLBACK_URL = os.getenv("AUTH_CALLBACK_URL", f"{SITE_URL}/auth/callback")
    ACCESS_COOKIE = "sb_access_token"

    if not SUPABASE_URL or not SUPABASE_ANON_KEY:
        raise RuntimeError("Missing Supabase env vars")

settings = Settings()
