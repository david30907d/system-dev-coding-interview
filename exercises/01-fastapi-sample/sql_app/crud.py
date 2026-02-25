import secrets
from datetime import datetime

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import models, schemas

pwd_context = PasswordHash([BcryptHasher()])


class UserNotFoundError(Exception):
    pass


class UserDeleteConflictError(Exception):
    pass


def get_user(db: Session, user_id: int, only_active: bool = True) -> models.User | None:
    query = db.query(models.User).filter(models.User.id == user_id)
    if only_active:
        query = query.filter(models.User.is_active.is_(True))
    return query.first()


def get_user_by_email(db: Session, email: str) -> models.User | None:
    return db.query(models.User).filter(models.User.email == email).first()


def get_user_by_token(db: Session, token: str) -> models.User | None:
    return (
        db.query(models.User)
        .filter(models.User.api_token == token, models.User.is_active.is_(True))
        .first()
    )


def get_users(
    db: Session, skip: int = 0, limit: int = 100, only_active: bool = True
) -> list[models.User]:
    query = db.query(models.User)
    if only_active:
        query = query.filter(models.User.is_active.is_(True))
    return query.offset(skip).limit(limit).all()


def _generate_unique_api_token(db: Session) -> str:
    while True:
        token = secrets.token_urlsafe(32)
        db_user = (
            db.query(models.User.id).filter(models.User.api_token == token).first()
        )
        if db_user is None:
            return token


def create_user(db: Session, user: schemas.UserCreate) -> models.User:
    hashed_password = pwd_context.hash(user.password)
    db_user = models.User(
        email=user.email,
        api_token=_generate_unique_api_token(db),
        hashed_password=hashed_password,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


def get_item(
    db: Session,
    user_id: int,
    item_id: int,
) -> models.Item | None:
    q = db.query(models.Item).filter(
        models.Item.owner_id == user_id, models.Item.id == item_id
    )
    return q.first()


def get_items(
    db: Session,
    skip: int = 0,
    limit: int = 100,
    owner_id: int | None = None,
    done: bool | None = None,
    created_at_from: datetime | None = None,
    created_at_to: datetime | None = None,
) -> list[models.Item]:
    query = db.query(models.Item)
    if owner_id is not None:
        query = query.filter(models.Item.owner_id == owner_id)
    if done is not None:
        query = query.filter(models.Item.done == done)
    if created_at_from is not None and created_at_to is not None:
        query = query.filter(
            models.Item.created_at >= created_at_from,
            models.Item.created_at < created_at_to,
        )
    return query.order_by(models.Item.created_at.desc()).offset(skip).limit(limit).all()


def create_user_item(
    db: Session, item: schemas.ItemCreate, user_id: int
) -> models.Item:
    db_item = models.Item(**item.model_dump(), owner_id=user_id)
    db.add(db_item)
    db.commit()
    db.refresh(db_item)
    return db_item


def update_user_item(
    db: Session, item: schemas.ItemUpdate, db_item: models.Item
) -> models.Item:
    if item.title is not None:
        db_item.title = item.title
    if item.description is not None:
        db_item.description = item.description
    if item.done is not None:
        db_item.done = item.done
    db.commit()
    db.refresh(db_item)
    return db_item


def deactivate_user_and_transfer_items(
    db: Session, user_id: int
) -> tuple[models.User, int | None, int]:
    # dependency-level auth reads may have opened a deferred transaction
    db.rollback()
    db.execute(text("BEGIN IMMEDIATE"))
    try:
        target_user = get_user(db, user_id=user_id, only_active=True)
        if target_user is None:
            raise UserNotFoundError

        target_user_items = db.query(models.Item).filter(
            models.Item.owner_id == user_id
        )
        successor_user = (
            db.query(models.User)
            .filter(models.User.is_active.is_(True), models.User.id != user_id)
            .order_by(models.User.id.asc())
            .first()
        )

        reassigned_items = 0
        if successor_user is None:
            has_items = target_user_items.first() is not None
            if has_items:
                raise UserDeleteConflictError
        else:
            reassigned_items = target_user_items.update(
                {models.Item.owner_id: successor_user.id},
                synchronize_session=False,
            )

        target_user.is_active = False
        db.commit()
        db.refresh(target_user)
        reassigned_to = successor_user.id if successor_user is not None else None
        return target_user, reassigned_to, reassigned_items
    except Exception:
        db.rollback()
        raise
