import os
from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
from fastapi import HTTPException, Depends
from fastapi.security import OAuth2PasswordBearer

SECRET = os.getenv("JWT_SECRET", "dev-secret-change-this")
ALGORITHM = "HS256"
TOKEN_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "720"))
oauth_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

def create_token(username: str):
    expires = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": username, "exp": expires}, SECRET, algorithm=ALGORITHM)

def current_user(token: str = Depends(oauth_scheme)):
    try:
        payload = jwt.decode(token, SECRET, algorithms=[ALGORITHM])
        username = payload.get("sub")
        if not username: raise ValueError("missing subject")
        return {"username": username, "role": "admin"}
    except (JWTError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
