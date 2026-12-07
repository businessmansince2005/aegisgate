import hashlib, secrets, os
from fastapi import Header, HTTPException
from . import db

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "local-admin-token")

def digest(value): return hashlib.sha256(value.encode()).hexdigest()

async def virtual_key(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer ag_live_"):
        raise HTTPException(401, "invalid virtual key")
    raw = authorization.removeprefix("Bearer ")
    key_id, _, secret = raw.removeprefix("ag_live_").partition("_")
    if not key_id or not secret: raise HTTPException(401, "invalid virtual key")
    row = await db.get_key(key_id)
    if not row or not secrets.compare_digest(row['secret_hash'], digest(secret)):
        raise HTTPException(401, "invalid virtual key")
    return dict(row)

def require_admin(authorization: str):
    if not secrets.compare_digest(authorization.removeprefix("Bearer "), ADMIN_TOKEN):
        raise HTTPException(403, "admin authorization required")
