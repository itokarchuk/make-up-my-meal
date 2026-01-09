from supabase import create_client
import os

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY")

supabase = create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


def supabase_for_user(access_token: str):
    """
    Returns a supabase client authenticated as the user
    (so RLS policies apply).
    """
    supabase.postgrest.auth(access_token)
    return supabase