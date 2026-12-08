from config import OWNER_IDS, ADMIN_IDS
from database.queries import get_database_admin_ids


async def is_admin(user_id: int) -> bool:
    """Owner, admin из .env или админ, добавленный через /addadmin."""
    return (
        user_id in OWNER_IDS
        or user_id in ADMIN_IDS
        or user_id in await get_database_admin_ids()
    )
