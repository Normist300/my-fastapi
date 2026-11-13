from fastapi import APIRouter

from app.api.v1.routes import auth, group, task, user

api_router = APIRouter()
api_router.include_router(user.router)
api_router.include_router(task.router)
api_router.include_router(group.router)
api_router.include_router(auth.router)
