"""Settings API: connection and default encoding values."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.schemas import (
    SettingsResponse,
    SettingsUpdate,
    TestConnectionRequest,
    TestConnectionResponse,
    validate_effective_local_output,
)
from app.models.settings import SETTINGS_ROW_ID, Settings
from app.security import normalize_immich_api_base
from app.services.immich_client import ImmichClient

router = APIRouter()


async def get_settings_row(db: AsyncSession) -> Settings:
    result = await db.execute(select(Settings).where(Settings.id == SETTINGS_ROW_ID))
    row = result.scalar_one_or_none()
    if row is None:
        raise RuntimeError("Settings row missing -- init_settings() did not run")
    return row


@router.get("", response_model=SettingsResponse)
async def read_settings(db: AsyncSession = Depends(get_db)):
    row = await get_settings_row(db)
    return SettingsResponse.from_settings(row)


@router.put("", response_model=SettingsResponse)
async def update_settings(data: SettingsUpdate, db: AsyncSession = Depends(get_db)):
    row = await get_settings_row(db)
    # An explicit null in the body means "leave as it is", like an omitted key:
    # every Settings column is NOT NULL, so writing one back would fail the commit.
    updates = {
        key: value
        for key, value in data.model_dump(exclude_unset=True).items()
        if value is not None
    }
    try:
        validate_effective_local_output(
            updates.get("output_mode", row.output_mode),
            updates.get("local_output_dir", row.local_output_dir),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "type": "value_error",
                    "loc": ["body", "local_output_dir"],
                    "msg": f"Value error, {exc}",
                }
            ],
        ) from exc
    key_cleared = False
    if "immich_api_base" in updates and normalize_immich_api_base(
        updates["immich_api_base"]
    ) != normalize_immich_api_base(row.immich_api_base):
        # The stored key belongs to the old server. Never let it follow a URL
        # change unless the request supplies a replacement key for the new one.
        new_key = updates.get("immich_api_key")
        if not (new_key and new_key.strip()):
            key_cleared = bool(row.immich_api_key)
            updates["immich_api_key"] = ""
    for key, value in updates.items():
        setattr(row, key, value)
    await db.commit()
    await db.refresh(row)
    response = SettingsResponse.from_settings(row)
    response.immich_api_key_cleared = key_cleared
    return response


@router.post("/test-connection", response_model=TestConnectionResponse)
async def test_connection(
    data: TestConnectionRequest, db: AsyncSession = Depends(get_db)
):
    row = await get_settings_row(db)
    supplied_base = data.immich_api_base or None
    supplied_key = data.immich_api_key or None
    if supplied_base and normalize_immich_api_base(
        supplied_base
    ) != normalize_immich_api_base(row.immich_api_base):
        api_base = supplied_base
        if not (supplied_key and supplied_key.strip()):
            return TestConnectionResponse(
                ok=False,
                error="API key is required when testing a different API base URL",
            )
        api_key = supplied_key
    else:
        api_base = supplied_base or row.immich_api_base
        api_key = supplied_key or row.immich_api_key

    if not api_base or not api_key:
        return TestConnectionResponse(ok=False, error="API base and key are required")

    if not api_base.endswith("/"):
        api_base += "/"

    allow_insecure_ssl = (
        data.immich_allow_insecure_ssl
        if data.immich_allow_insecure_ssl is not None
        else row.immich_allow_insecure_ssl
    )
    client = ImmichClient(
        api_base=api_base,
        api_key=api_key,
        retry_max=0,
        verify_ssl=not allow_insecure_ssl,
    )
    ok, error = await asyncio.to_thread(client.test_connection)
    if not ok:
        if error and "404" in error and "/api" not in api_base.rstrip("/").lower():
            error += " -- does the URL include the /api suffix, e.g. https://photos.example.com/api?"
        return TestConnectionResponse(ok=False, error=error)

    info = await asyncio.to_thread(client.server_info)
    version = None
    if info:
        version = f"{info.get('major')}.{info.get('minor')}.{info.get('patch')}"
    return TestConnectionResponse(ok=True, server_version=version)
