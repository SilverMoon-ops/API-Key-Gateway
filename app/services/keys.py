import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import ApiError
from app.models import STATUS_ACTIVE, ApiKey, Organization
from app.security import GeneratedKey, generate_key, hash_secret

# At most this many usable keys per organization (DESIGN.md, D3).
# "Usable" = not revoked and not expired.
MAX_USABLE_KEYS = 3
_PREFIX_RETRIES = 5


async def create_key(
    session: AsyncSession, pepper: str, org_id: uuid.UUID
) -> tuple[ApiKey, GeneratedKey]:
    # Lock the organization row. Two concurrent "create key" calls for the same
    # organization queue here, so both cannot see "2 keys" and both add a third.
    org = (
        await session.execute(
            select(Organization.id).where(Organization.id == org_id).with_for_update()
        )
    ).one_or_none()
    if org is None:
        raise ApiError(404, "org_not_found", "Organization not found.")

    usable = (
        await session.execute(
            select(func.count())
            .select_from(ApiKey)
            .where(
                ApiKey.org_id == org_id,
                ApiKey.status == STATUS_ACTIVE,
                or_(ApiKey.expires_at.is_(None), ApiKey.expires_at > func.now()),
            )
        )
    ).scalar_one()
    if usable >= MAX_USABLE_KEYS:
        raise ApiError(
            409,
            "key_limit_reached",
            f"An organization can have at most {MAX_USABLE_KEYS} usable keys. Revoke one first.",
        )

    for _ in range(_PREFIX_RETRIES):
        generated = generate_key()
        row = ApiKey(
            org_id=org_id,
            prefix=generated.prefix,
            secret_hash=hash_secret(pepper, generated.secret),
        )
        try:
            async with session.begin_nested():
                session.add(row)
        except IntegrityError:
            continue  # the 8-char prefix collided with an existing key; try another
        await session.commit()
        await session.refresh(row)
        return row, generated
    raise ApiError(500, "key_generation_failed", "Could not generate a unique key.")
