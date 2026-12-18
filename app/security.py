"""Write protection. If ADMIN_TOKEN is set, every write request must send it in the X-Admin-Token header.
Reading is always public. If ADMIN_TOKEN is empty (local development), writes are open and the app logs a warning."""
import logging

from fastapi import Header, HTTPException, status

from app.config import settings

log = logging.getLogger("smogroute.security")


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    if not settings.admin_token:
        return
    if x_admin_token != settings.admin_token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Write access needs a valid X-Admin-Token header")
