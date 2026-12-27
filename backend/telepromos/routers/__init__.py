from .admin import router as admin_router
from .bookmarks import router as bookmarks_router
from .deals import router as deals_router
from .deals_admin import router as deals_admin_router
from .brands_admin import router as brands_admin_router
from .ingestion_admin import router as ingestion_admin_router
from .me import router as me_router
from .refresh import router as refresh_router
from .telegram import router as telegram_router

__all__ = [
    "admin_router",
    "bookmarks_router",
    "deals_admin_router",
    "deals_router",
    "ingestion_admin_router",
    "me_router",
    "refresh_router",
    "telegram_router",
]