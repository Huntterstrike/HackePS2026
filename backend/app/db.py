from functools import lru_cache

from supabase import Client, create_client

from backend.app import config


class SupabaseNotConfigured(RuntimeError):
    pass


@lru_cache
def get_client() -> Client:
    """Cliente con la service key: salta RLS. Solo para backend y workers."""
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
        raise SupabaseNotConfigured("Faltan SUPABASE_URL y SUPABASE_SERVICE_KEY en .env")
    return create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_KEY)
