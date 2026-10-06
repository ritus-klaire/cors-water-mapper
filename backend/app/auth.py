"""Login, roles and tokens. Small on purpose, but the shape (users table, roles, signed tokens) scales.

- Passwords: scrypt (stdlib), per-user salt. Never stored or logged in plain text.
- Session: signed JWT (HS256) in an HttpOnly cookie, or as a Bearer token for scripts.
- Roles: viewer (read) < collector (read + add field records) < admin (everything, manages users).
- Secrets come from environment variables only (AUTH_SECRET, ADMIN_USERNAME, ADMIN_PASSWORD).
"""
from __future__ import annotations
import base64, hashlib, hmac, os, re, secrets, time
from typing import Callable
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

ROLES = {"viewer": 1, "collector": 2, "admin": 3}
COOKIE = "cors_session"
MIN_PASSWORD = 12
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,40}$")

def _secret() -> str:
    s = os.getenv("AUTH_SECRET", "")
    if len(s) < 32:
        raise RuntimeError("AUTH_SECRET must be set to a random string of at least 32 characters.")
    return s

def check_config() -> None:
    """Called at startup so a missing secret stops the app instead of leaving it open."""
    _secret()

# ---- passwords ----
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(dk).decode()

def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        salt, dk = base64.b64decode(salt), base64.b64decode(dk)
        got = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(got, dk)
    except Exception:
        return False

_DUMMY = hash_password("not-a-real-password")  # keeps timing similar for unknown usernames

# ---- tokens ----
def _hours() -> float:
    return float(os.getenv("AUTH_TOKEN_HOURS", "168"))

def make_token(username: str, role: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": username, "role": role, "iat": now, "exp": now + int(_hours() * 3600)}, _secret(), algorithm="HS256")

def read_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, _secret(), algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None

# ---- login throttle (per process; fine for one free instance, move to the DB/Redis when scaling out) ----
_fails: dict[str, list[float]] = {}
WINDOW, MAX_FAILS = 900, 8
def _throttled(key: str) -> bool:
    now = time.time(); _fails[key] = [t for t in _fails.get(key, []) if now - t < WINDOW]
    return len(_fails[key]) >= MAX_FAILS

# ---- wiring ----
router = APIRouter(prefix="/auth", tags=["auth"])
_oauth = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)
_store = None
def init(store) -> None:
    global _store
    _store = store
    try: seed_admin()
    except Exception:  # database may be asleep (Neon free); retried on first login
        pass

def seed_admin() -> None:
    """Create the first admin from env vars, only when there are no users yet."""
    name, pw = os.getenv("ADMIN_USERNAME", ""), os.getenv("ADMIN_PASSWORD", "")
    if not name or not pw or _store.count_users() > 0: return
    if not USERNAME_RE.match(name) or len(pw) < MIN_PASSWORD:
        raise RuntimeError(f"ADMIN_USERNAME must be 3-40 letters/digits and ADMIN_PASSWORD at least {MIN_PASSWORD} characters.")
    _store.create_user(name, hash_password(pw), "admin")

def current_user(request: Request, bearer: str | None = Depends(_oauth)) -> dict:
    token = bearer or request.cookies.get(COOKIE)
    claims = read_token(token) if token else None
    user = _store.get_user(claims["sub"]) if claims else None
    if not user or not user["active"]:
        raise HTTPException(401, "Login required", headers={"WWW-Authenticate": "Bearer"})
    return user

def require(role: str) -> Callable:
    def dep(user: dict = Depends(current_user)) -> dict:
        if ROLES[user["role"]] < ROLES[role]:
            raise HTTPException(403, f"This needs the {role} role (you are {user['role']}).")
        return user
    return dep

def _authenticate(request: Request, username: str, password: str) -> dict:
    ip = request.client.host if request.client else "?"
    key = f"{ip}|{username.lower()}"
    if _throttled(key): raise HTTPException(429, "Too many failed logins. Wait 15 minutes.")
    if _store.count_users() == 0:
        try: seed_admin()
        except RuntimeError: pass
    user = _store.get_user(username)
    ok = verify_password(password, user["password_hash"] if user else _DUMMY)
    if not (user and user["active"] and ok):
        _fails.setdefault(key, []).append(time.time())
        raise HTTPException(401, "Wrong username or password")
    _fails.pop(key, None)
    return user

class LoginIn(BaseModel):
    username: str
    password: str

@router.post("/login")
def login(body: LoginIn, request: Request, response: Response):
    user = _authenticate(request, body.username, body.password)
    token = make_token(user["username"], user["role"])
    response.set_cookie(COOKIE, token, max_age=int(_hours() * 3600), httponly=True, samesite="strict",
                        secure=os.getenv("COOKIE_SECURE", "1") != "0", path="/")
    return {"username": user["username"], "role": user["role"], "access_token": token, "token_type": "bearer"}

@router.post("/token", include_in_schema=False)
def token(request: Request, form: OAuth2PasswordRequestForm = Depends()):
    """Form login so the 'Authorize' button on /docs works."""
    user = _authenticate(request, form.username, form.password)
    return {"access_token": make_token(user["username"], user["role"]), "token_type": "bearer"}

@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}

@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"username": user["username"], "role": user["role"]}

class NewUser(BaseModel):
    username: str
    password: str
    role: str = "collector"

@router.post("/users", status_code=201)
def create_user(body: NewUser, _: dict = Depends(require("admin"))):
    if body.role not in ROLES: raise HTTPException(422, "role must be viewer, collector or admin")
    if not USERNAME_RE.match(body.username): raise HTTPException(422, "username: 3-40 letters, digits, . _ -")
    if len(body.password) < MIN_PASSWORD: raise HTTPException(422, f"password must be at least {MIN_PASSWORD} characters")
    if _store.get_user(body.username): raise HTTPException(409, "username already exists")
    _store.create_user(body.username, hash_password(body.password), body.role)
    return {"username": body.username, "role": body.role}

@router.get("/users")
def list_users(_: dict = Depends(require("admin"))):
    return [{k: u[k] for k in ("username", "role", "active")} for u in _store.list_users()]

@router.post("/users/{username}/disable")
def disable_user(username: str, admin: dict = Depends(require("admin"))):
    if username == admin["username"]: raise HTTPException(422, "You cannot disable yourself")
    if not _store.get_user(username): raise HTTPException(404, "no such user")
    _store.set_user_active(username, False)
    return {"username": username, "active": False}

class PasswordChange(BaseModel):
    current_password: str
    new_password: str

@router.post("/password")
def change_password(body: PasswordChange, user: dict = Depends(current_user)):
    if not verify_password(body.current_password, user["password_hash"]): raise HTTPException(401, "Current password is wrong")
    if len(body.new_password) < MIN_PASSWORD: raise HTTPException(422, f"password must be at least {MIN_PASSWORD} characters")
    _store.set_user_password(user["username"], hash_password(body.new_password))
    return {"ok": True}
