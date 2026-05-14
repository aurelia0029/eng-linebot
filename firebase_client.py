import os
import firebase_admin
from firebase_admin import credentials, firestore
from dotenv import load_dotenv

load_dotenv()

_db = None


def get_db():
    global _db
    if _db is None:
        if not firebase_admin._apps:
            cred_path = os.getenv('FIREBASE_CREDENTIALS_PATH')
            if not cred_path:
                raise RuntimeError("FIREBASE_CREDENTIALS_PATH environment variable not set")
            cred = credentials.Certificate(cred_path)
            firebase_admin.initialize_app(cred)
        _db = firestore.client()
    return _db


class _DBProxy:
    """Proxy that defers Firebase initialization until first use."""
    def __getattr__(self, name):
        # Dunder attributes not defined on this class don't exist on the proxy
        # itself; raise AttributeError so callers (e.g. unittest.mock
        # introspection) get the expected "not found" signal instead of
        # accidentally triggering Firebase initialisation.
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return getattr(get_db(), name)


db = _DBProxy()
