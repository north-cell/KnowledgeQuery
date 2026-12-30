import re

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from core.auth.jwt import get_current_user, TokenData
from core.databases import get_db
from services.account import MAX_PASSWORD_BYTES, register_user, login_user


class PhoneRequest(BaseModel):
    phone_number: str

    @field_validator('phone_number')
    @classmethod
    def valid_phone(cls, value):
        value = value.strip()
        if not re.fullmatch(r'1[3-9][0-9]{9}', value):
            raise ValueError('请输入有效的 11 位中国大陆手机号')
        return value


class UserRegisterRequest(PhoneRequest):
    password: str
    name: str

    @field_validator('name')
    @classmethod
    def valid_name(cls, value):
        value = value.strip()
        if not 2 <= len(value) <= 20:
            raise ValueError('姓名长度需为 2~20 个字符')
        return value

    @field_validator('password')
    @classmethod
    def valid_password(cls, value):
        if not value.strip() or not 6 <= len(value) <= 64 or len(value.encode()) > MAX_PASSWORD_BYTES:
            raise ValueError('密码长度需为 6~64 位（UTF-8 编码不超过 72 字节）')
        return value


class UserLoginRequest(PhoneRequest):
    password: str

    @field_validator('password')
    @classmethod
    def valid_password(cls, value):
        if not value or len(value.encode()) > MAX_PASSWORD_BYTES:
            raise ValueError('请输入密码（UTF-8 编码不超过 72 字节）')
        return value


router = APIRouter()

@router.post("/register", summary="用户注册")
async def register(request: UserRegisterRequest, db: Session = Depends(get_db)):
    try:
        user = register_user(db, request.phone_number, request.password, request.name)
        return {
            "code": 200,
            "message": "注册成功",
            "data": user
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception:
        return {
            "code": 500,
            "message": "注册失败，请稍后重试",
            "data": None
        }

# 修改登录接口，支持表单登录和JWT
@router.post("/login", summary="用户登录")
async def login(request: UserLoginRequest, db: Session = Depends(get_db)):
    try:
        user = login_user(db, request.phone_number, request.password)
        return {
            "code": 200,
            "message": "登录成功",
            "data": user
        }
    except HTTPException as e:
        return {
            "code": e.status_code,
            "message": e.detail,
            "data": None
        }
    except Exception:
        return {
            "code": 500,
            "message": "登录失败，请稍后重试",
            "data": None
        }

# 添加OAuth2兼容的登录端点（可选，用于swagger文档）
@router.post("/token", summary="OAuth2兼容登录")
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    try:
        user = login_user(db, form_data.username, form_data.password)
        return {
            "access_token": user["access_token"],
            "token_type": "bearer"
        }
    except HTTPException as e:
        raise e
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="登录失败，请稍后重试"
        )

# 测试受保护的接口
@router.get("/me", summary="获取当前用户信息")
async def read_users_me(current_user: TokenData = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "code": 200,
        "message": "获取成功",
        "data": {
            "user_id": current_user.user_id,
            "phone_number": current_user.phone_number,
            "role_type": current_user.role_type
        }
    }
