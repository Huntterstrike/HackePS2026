import threading

from supabase import Client, create_client

from backend.app import config


class SupabaseNotConfigured(RuntimeError):
    pass


_local = threading.local()


def get_client() -> Client:
    """Cliente con la service key: salta RLS. Solo para backend y workers.

    Uno por hilo: el cliente de supabase-py usa una conexión HTTP/2 de httpx que no aguanta peticiones
    simultáneas desde varios hilos (`httpx.ReadError: WinError 10035` al descargar en paralelo). FastAPI
    ejecuta los endpoints síncronos en un pool de hilos, así que dos peticiones a la vez podían pisarse.
    """
    client = getattr(_local, "client", None)
    if client is None:
        if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_KEY:
            raise SupabaseNotConfigured("Faltan SUPABASE_URL y SUPABASE_SERVICE_KEY en .env")
        client = _local.client = create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_KEY)
    return client
