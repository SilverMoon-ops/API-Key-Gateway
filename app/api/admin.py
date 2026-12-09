import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import SessionDep, SettingsDep, require_admin
from app.errors import ApiError
from app.models import Organization, Plan
from app.schemas import KeyCreated, OrgCreate, OrgOut, PlanChange, PlanCreate, PlanOut
from app.services.keys import create_key

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])


async def _plan_by_name(session: AsyncSession, name: str) -> Plan:
    plan = (await session.execute(select(Plan).where(Plan.name == name))).scalar_one_or_none()
    if plan is None:
        raise ApiError(404, "plan_not_found", f"Plan '{name}' does not exist.")
    return plan


@router.post("/plans", status_code=201)
async def create_plan(body: PlanCreate, session: SessionDep) -> PlanOut:
    plan = Plan(**body.model_dump())
    session.add(plan)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ApiError(409, "plan_name_taken", f"Plan '{body.name}' already exists.") from exc
    await session.refresh(plan)
    return PlanOut(
        id=plan.id,
        name=plan.name,
        rate_per_sec=plan.rate_per_sec,
        burst=plan.burst,
        monthly_quota=plan.monthly_quota,
    )


@router.post("/orgs", status_code=201)
async def create_org(body: OrgCreate, session: SessionDep) -> OrgOut:
    plan = await _plan_by_name(session, body.plan)
    org = Organization(name=body.name, plan_id=plan.id)
    session.add(org)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ApiError(
            409, "org_name_taken", f"Organization '{body.name}' already exists."
        ) from exc
    await session.refresh(org)
    return OrgOut(id=org.id, name=org.name, plan=plan.name, created_at=org.created_at)


@router.patch("/orgs/{org_id}/plan")
async def change_plan(org_id: uuid.UUID, body: PlanChange, session: SessionDep) -> OrgOut:
    plan = await _plan_by_name(session, body.plan)
    org = await session.get(Organization, org_id, with_for_update=True)
    if org is None:
        raise ApiError(404, "org_not_found", "Organization not found.")
    org.plan_id = plan.id
    await session.commit()
    await session.refresh(org)
    return OrgOut(id=org.id, name=org.name, plan=plan.name, created_at=org.created_at)


@router.post("/orgs/{org_id}/keys", status_code=201)
async def create_org_key(
    org_id: uuid.UUID, session: SessionDep, settings: SettingsDep
) -> KeyCreated:
    row, generated = await create_key(session, settings.key_pepper, org_id)
    return KeyCreated(
        key_id=row.id,
        org_id=row.org_id,
        prefix=row.prefix,
        key=generated.full,
        created_at=row.created_at,
        expires_at=row.expires_at,
    )
