"""Live progress: clients connect here to receive run/asset events."""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings
from app.security import (
    host_is_allowed,
    origin_matches_request,
    request_origin_schemes,
)
from app.services.websocket_manager import websocket_manager

router = APIRouter()


@router.websocket("/ws")
async def progress_socket(websocket: WebSocket):
    host = websocket.headers.get("host", "")
    if not host_is_allowed(websocket.headers.get("host"), settings.TRUSTED_HOSTS):
        await websocket.close(code=1008)
        return
    origin = websocket.headers.get("origin")
    if origin is not None:
        schemes = request_origin_schemes(
            websocket.url.scheme, websocket.headers.get("x-forwarded-proto")
        )
        if not origin_matches_request(origin, schemes, host):
            await websocket.close(code=1008)
            return

    await websocket_manager.connect(websocket)
    try:
        while True:
            # Clients don't send anything meaningful; just keep the
            # connection open until they disconnect.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        websocket_manager.disconnect(websocket)
