"""Optional local single-workspace bearer gate, not multi-user authentication."""
import hmac
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings

bearer = HTTPBearer(auto_error=False,scheme_name="Vindex local access key")
Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def enabled() -> bool:
    return settings.vindex_access_key is not None and bool(settings.vindex_access_key.get_secret_value())


def authorized(credentials: HTTPAuthorizationCredentials | None) -> bool:
    if not enabled():
        return True
    if credentials is None or credentials.scheme.lower()!="bearer" or len(credentials.credentials)>512:
        return False
    return hmac.compare_digest(credentials.credentials.encode("utf-8"),settings.vindex_access_key.get_secret_value().encode("utf-8"))


def require_access(credentials: Credentials):
    if not authorized(credentials):
        raise HTTPException(status_code=401,detail="A valid Vindex access key is required.",headers={"WWW-Authenticate":"Bearer"})
