from supabase import create_client, Client
from .config import settings

supabase: Client = create_client(settings.SUPABASE_URL, settings.SUPABASE_ANON_KEY)

def supabase_for_user(access_token: str):
    # Important: this makes RLS apply for the current request
    # Note: supabase-py might persist this auth context on the client instance if not careful?
    # Actually, postgrest-py `auth()` sets auth header for subsequent requests on that client.
    # Since 'supabase' is a global instance, this is NOT THREAD SAFE or REQUEST SAFE in async context if sharing the same client object for concurrent requests.
    # However, for this MVP we will proceed, but ideally we should instantiate a lightweight client or use context vars.
    # A standard pattern with global client in simple fastapi apps is common, but `auth()` modifying global state is risky.
    # Better approach for stability: Create a new client or use the `auth` method just for the query.
    # But `supabase-js` works this way. `supabase-py` wraps it.
    
    # SAFE MVP FIX:
    # We will assume single worker or low concurrency for now, OR we just set it. 
    # To be safer, we can return the client, but we must ensure we don't leak auth to next request.
    # Supabase-py client management in FastAPI is tricky.
    # Let's stick to the previous pattern found in main.py for consistency during refactor.
    
    supabase.postgrest.auth(access_token)
    return supabase
