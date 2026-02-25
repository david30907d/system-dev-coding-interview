from datetime import datetime, timedelta
from typing import Annotated, Generator

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from sqlalchemy.orm import Session

from . import crud, models, schemas
from .database import SessionLocal, engine

models.Base.metadata.create_all(bind=engine)

app = FastAPI()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


db_session = Depends(get_db)


def get_current_user(
    x_api_token: Annotated[str | None, Header(alias="X-API-TOKEN")] = None,
    db: Session = db_session,
) -> models.User:
    if x_api_token is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    db_user = crud.get_user_by_token(db, token=x_api_token)
    if db_user is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return db_user


authenticated_user = Depends(get_current_user)
DateQueryParam = Annotated[str | None, Query(pattern=r"^\d{8}$")]  # YYYYMMDD


def resolve_date_range(
    date: str | None,
) -> tuple[datetime | None, datetime | None]:
    if date is None:
        return None, None
    try:
        date_from = datetime.strptime(date, "%Y%m%d")
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="date must be a valid YYYYMMDD date"
        ) from exc
    return date_from, date_from + timedelta(days=1)


@app.get("/health-check", response_model=schemas.HealthCheck)
def health_check() -> schemas.HealthCheck:
    return schemas.HealthCheck(status="ok")


@app.post("/users", response_model=schemas.UserCreated)
def create_user(
    user: schemas.UserCreate,
    db: Session = db_session,
) -> schemas.UserCreated:
    db_user = crud.get_user_by_email(db, email=user.email)
    if db_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    created_user = crud.create_user(db=db, user=user)
    return schemas.UserCreated(
        id=created_user.id,
        email=created_user.email,
        is_active=created_user.is_active,
        items=[],
        token=created_user.api_token,
    )


@app.get("/users", response_model=list[schemas.User])
def read_users(
    skip: int = 0,
    limit: int = 100,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> list[models.User]:
    users = crud.get_users(db, skip=skip, limit=limit, only_active=True)
    return users


@app.get("/users/{user_id}", response_model=schemas.User)
def read_user(
    user_id: int,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> models.User:
    db_user = crud.get_user(db, user_id=user_id, only_active=True)
    if db_user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return db_user


@app.post("/users/{user_id}/items", response_model=schemas.Item)
def create_item_for_user(
    user_id: int,
    item: schemas.ItemCreate,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> models.Item:
    owner = crud.get_user(db, user_id=user_id, only_active=True)
    if owner is None:
        raise HTTPException(status_code=404, detail="User not found")
    return crud.create_user_item(db=db, item=item, user_id=owner.id)


@app.get("/users/{user_id}/items", response_model=list[schemas.Item])
def read_user_items(
    user_id: int,
    date: DateQueryParam = None,
    done: bool | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> list[models.Item]:
    owner = crud.get_user(db, user_id=user_id, only_active=True)
    if owner is None:
        raise HTTPException(status_code=404, detail="User not found")
    created_at_from, created_at_to = resolve_date_range(date)
    return crud.get_items(
        db,
        skip=skip,
        limit=limit,
        owner_id=user_id,
        done=done,
        created_at_from=created_at_from,
        created_at_to=created_at_to,
    )


@app.get("/items", response_model=list[schemas.Item])
def read_items(
    date: DateQueryParam = None,
    done: bool | None = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> list[models.Item]:
    created_at_from, created_at_to = resolve_date_range(date)
    return crud.get_items(
        db,
        skip=skip,
        limit=limit,
        done=done,
        created_at_from=created_at_from,
        created_at_to=created_at_to,
    )


@app.patch("/users/{user_id}/items/{item_id}", response_model=schemas.Item)
def update_item_for_user(
    user_id: int,
    item_id: int,
    item: schemas.ItemUpdate,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> models.Item:
    db_item = crud.get_item(
        db=db,
        user_id=user_id,
        item_id=item_id,
    )
    if db_item is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return crud.update_user_item(db=db, item=item, db_item=db_item)


@app.delete("/users/{user_id}", response_model=schemas.DeleteUserResult)
def delete_user(
    user_id: int,
    db: Session = db_session,
    _: models.User = authenticated_user,
) -> schemas.DeleteUserResult:
    try:
        _, reassigned_to, reassigned_items = crud.deactivate_user_and_transfer_items(
            db=db, user_id=user_id
        )
    except crud.UserNotFoundError as exc:
        raise HTTPException(status_code=404, detail="User not found") from exc
    except crud.UserDeleteConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete the last active user while owning items",
        ) from exc

    return schemas.DeleteUserResult(
        id=user_id,
        reassigned_to=reassigned_to,
        reassigned_items=reassigned_items,
    )
