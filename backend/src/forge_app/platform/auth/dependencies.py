from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth import service
from forge_app.platform.auth.models import User
from forge_app.platform.db import get_session

DbSession = Annotated[AsyncSession, Depends(get_session)]


async def current_user(request: Request, db: DbSession) -> User:
    """The logged-in user, or 401. Use as ``user: CurrentUser`` in a route."""
    token = request.cookies.get(request.app.state.settings.session_cookie_name)
    user = await service.resolve_session(db, token) if token else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not logged in.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
