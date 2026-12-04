from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.models import Campaign
from app.schemas import CampaignCreate, CampaignOut, CampaignUpdate
from app.services.bootstrap import get_or_create_active_campaign

router = APIRouter(prefix="/api/campaigns", tags=["campaigns"])


@router.get("", response_model=list[CampaignOut])
async def list_campaigns(db: AsyncSession = Depends(get_db)):
    await get_or_create_active_campaign(db)
    res = await db.execute(select(Campaign).order_by(Campaign.id.desc()))
    return list(res.scalars().all())


@router.get("/active", response_model=CampaignOut)
async def get_active_campaign(db: AsyncSession = Depends(get_db)):
    return await get_or_create_active_campaign(db)


@router.post("", response_model=CampaignOut)
async def create_campaign(payload: CampaignCreate, db: AsyncSession = Depends(get_db)):
    # Mark others inactive if new one is created
    res = await db.execute(select(Campaign).where(Campaign.is_active.is_(True)))
    for c in res.scalars().all():
        c.is_active = False
    campaign = Campaign(**payload.model_dump(), is_active=True)
    db.add(campaign)
    await db.commit()
    await db.refresh(campaign)
    return campaign


@router.patch("/{campaign_id}", response_model=CampaignOut)
async def update_campaign(
    campaign_id: int,
    payload: CampaignUpdate,
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Campaign).where(Campaign.id == campaign_id))
    campaign = res.scalar_one_or_none()
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campaign not found")
    data = payload.model_dump(exclude_unset=True)
    if data.get("is_active") is True:
        others = await db.execute(select(Campaign).where(Campaign.id != campaign_id))
        for other in others.scalars().all():
            other.is_active = False
    for k, v in data.items():
        setattr(campaign, k, v)
    await db.commit()
    await db.refresh(campaign)
    return campaign
