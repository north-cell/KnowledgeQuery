import hashlib
import hmac
import re
from datetime import timedelta

import bcrypt
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from core.auth.jwt import create_access_token, ACCESS_TOKEN_EXPIRE_MINUTES
from core.databases import User

BCRYPT_PREFIXES = ('$2a$', '$2b$', '$2y$')
MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    raw = password.encode('utf-8')
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError('密码不能超过 72 字节')
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode('ascii')


def is_legacy_md5_hash(stored: str) -> bool:
    return bool(re.fullmatch(r'[0-9a-fA-F]{32}', stored or ''))


def verify_password(password: str, stored: str) -> tuple[bool, bool]:
    raw = password.encode('utf-8')
    if not stored or len(raw) > MAX_PASSWORD_BYTES:
        return False, False
    if stored.startswith(BCRYPT_PREFIXES):
        try:
            return bcrypt.checkpw(raw, stored.encode('ascii')), False
        except ValueError:
            return False, False
    if is_legacy_md5_hash(stored):
        matched = hmac.compare_digest(hashlib.md5(raw).hexdigest(), stored.lower())
        return matched, matched
    return False, False


# 注册服务
def register_user(db: Session, phone_number: str, password: str, name: str):
    # 检查电话号码是否已被注册
    existing_user = db.query(User).filter(User.phone_number == phone_number).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="该电话号码已被注册"
        )
    
    # 创建新用户
    hashed_password = hash_password(password)
    new_user = User(
        phone_number=phone_number,
        password=hashed_password,
        name=name
    )
    
    # 添加到数据库
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    
    # 返回用户信息（不包含密码）
    user_dict = {
        "user_id": new_user.user_id,
        "name": new_user.name,
        "phone_number": new_user.phone_number,
        "role_type": new_user.role_type,
        "status": new_user.account_status
    }
    return user_dict

# 登录服务
def login_user(db: Session, phone_number: str, password: str):
    # 查找用户
    user = db.query(User).filter(User.phone_number == phone_number).first()
    
    # 用户不存在或密码错误
    matched, upgrade = verify_password(password, user.password) if user else (False, False)
    if not matched:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="电话号码或密码不正确"
        )
    
    # 检查用户状态
    if user.account_status == 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="账户已被禁用"
        )
    
    if upgrade:
        user.password = hash_password(password)
        db.commit()

    # 创建访问令牌
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={
            "user_id": user.user_id,
            "phone_number": user.phone_number,
            "role_type": user.role_type
        },
        expires_delta=access_token_expires
    )
    
    # 返回用户信息和访问令牌
    user_dict = {
        "user_id": user.user_id,
        "name": user.name,
        "phone_number": user.phone_number,
        "role_type": user.role_type,
        "access_token": access_token,
        "token_type": "bearer"
    }
    return user_dict
