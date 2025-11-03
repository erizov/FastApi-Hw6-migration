# app/router/auth.py

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jwt import encode, decode, ExpiredSignatureError, InvalidTokenError
from datetime import datetime, timedelta, timezone
from typing import Optional
from app.config import settings

# Создаём роутер
router = APIRouter()

# Параметры безопасности
SECRET_KEY = settings.AUTH_SECRET_KEY
ACCESS_TOKEN_EXPIRE_MINUTES = settings.AUTH_TOKEN_EXPIRE_MINUTES
ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

# Предустановленный пользователь
ADMIN_USER = {
    "username": settings.AUTH_LOGIN,
    "password": settings.AUTH_PASSWORD
}

# Функция создания токена
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# Функция проверки пользователя
def verify_user(username: str, password: str):
    return username == ADMIN_USER["username"] and password == ADMIN_USER["password"]

# ────────────── TOKEN ──────────────
@router.post(
    "/token",
    summary="Получение токена доступа",
    responses={
        200: {"description": "Токен успешно получен"},
        401: {"description": "Неверный логин или пароль"},
        422: {"description": "Неверные данные запроса"},
        500: {"description": "Внутренняя ошибка сервера"},
    },
)
async def login_for_access_token(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends()
):
    log = getattr(request.app.state, "log", None)

    try:
        user_ok = verify_user(form_data.username, form_data.password)

        if not user_ok:
            if log:
                await log.log_warning(
                    "auth",
                    f"Неудачная попытка получения токена",
                    {"username": form_data.username}
                )
            raise HTTPException(
                status_code=401,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )

        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": form_data.username}, expires_delta=access_token_expires
        )

        if log:
            await log.log_info(
                "auth",
                f"Токен выдан успешно",
                {"username": form_data.username}
            )

        return {"access_token": access_token, "token_type": "bearer"}

    except Exception as e:
        if log:
            await log.log_error("auth", f"Ошибка при получении токена: {e}", {"username": form_data.username})
        raise HTTPException(status_code=500, detail="Internal server error")


# ────────────── CURRENT USER ──────────────
async def get_current_user(token: str = Depends(oauth2_scheme), request: Request = None):
    """
    Проверяет JWT токен и возвращает имя пользователя.

    Статусы:
    - 200 OK: токен действителен, возвращает username
    - 401 Unauthorized: токен истёк, неверный или не содержит username
    """
    try:
        payload = decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            if request and hasattr(request.app.state, "log"):
                await request.app.state.log.log_error("auth", "Токен не содержит username")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    except ExpiredSignatureError:
        if request and hasattr(request.app.state, "log"):
            await request.app.state.log.log_warning("auth", "Токен истёк")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    except InvalidTokenError:
        if request and hasattr(request.app.state, "log"):
            await request.app.state.log.log_warning("auth", "Неверный токен")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalid")

    if request and hasattr(request.app.state, "log"):
        await request.app.state.log.log_info("auth", f"Токен проверен: {username}")

    return username
