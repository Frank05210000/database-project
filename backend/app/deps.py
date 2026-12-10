"""登入與角色授權（AAS-F-003、BR-21）。

每次請求都從資料庫重新讀取使用者與角色，所以管理員停用帳號或移除角色會立即生效。
"""
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import OrderItem, Product, ReturnItem, StoreStaff, User
from app.security import decode_token

bearer = HTTPBearer(auto_error=False)


def get_optional_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer),
                      db: Session = Depends(get_db)) -> User | None:
    if cred is None:
        return None
    user_id = decode_token(cred.credentials)
    if user_id is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "登入已失效，請重新登入")
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "帳號不存在或已停用")
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "請先登入")
    return user


def require_role(role: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if not user.has_role(role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"BR-21：此功能需要 {role} 角色")
        return user
    return checker


require_customer = require_role("customer")
require_staff = require_role("staff")
require_admin = require_role("admin")


def staff_store_id(db: Session, user: User) -> int | None:
    """沒有商店隸屬的工作人員為總部；非工作人員亦回傳 None。"""
    if not user.has_role("staff"):
        return None
    return db.scalar(select(StoreStaff.store_id).where(StoreStaff.user_id == user.user_id))


def store_order_ids(store_id: int):
    """含有指定商店商品的訂單，供訂單、退貨與摘要共用。"""
    return select(OrderItem.order_id).join(Product).where(Product.store_id == store_id)


def check_order_store(db: Session, user: User, order_id: int) -> None:
    store_id = staff_store_id(db, user)
    if store_id is not None and db.scalar(
        store_order_ids(store_id).where(OrderItem.order_id == order_id).limit(1)
    ) is None:
        raise HTTPException(404, "找不到訂單")


def check_order_manage_store(db: Session, user: User, order_id: int) -> None:
    """店員變更訂單狀態時，該訂單所有商品都須屬於本店，否則僅總部可操作（BR-21）。"""
    store_id = staff_store_id(db, user)
    if store_id is None:
        return
    if db.scalar(store_order_ids(store_id).where(OrderItem.order_id == order_id).limit(1)) is None:
        raise HTTPException(404, "找不到訂單")
    has_other = db.scalar(
        select(OrderItem.order_id).join(Product)
        .where(OrderItem.order_id == order_id, Product.store_id != store_id)
        .limit(1)
    )
    if has_other is not None:
        raise HTTPException(403, "BR-21：跨店訂單僅能由總部工作人員變更狀態")


def check_return_manage_store(db: Session, user: User, order_id: int) -> None:
    """店員審核退貨時，所有退貨商品都須屬於本店，否則僅總部可審核（BR-21）。"""
    store_id = staff_store_id(db, user)
    if store_id is None:
        return
    if db.scalar(store_order_ids(store_id).where(OrderItem.order_id == order_id).limit(1)) is None:
        raise HTTPException(404, "找不到訂單")
    has_any = db.scalar(select(ReturnItem.order_id).where(ReturnItem.order_id == order_id).limit(1))
    has_other = db.scalar(
        select(ReturnItem.order_id)
        .join(OrderItem, (OrderItem.order_id == ReturnItem.order_id) & (OrderItem.item_no == ReturnItem.item_no))
        .join(Product, Product.product_id == OrderItem.product_id)
        .where(ReturnItem.order_id == order_id, Product.store_id != store_id)
        .limit(1)
    )
    if has_any is None or has_other is not None:
        raise HTTPException(403, "BR-21：跨店或其他商店的退貨僅能由總部工作人員審核")
