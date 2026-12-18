"""Session-scoped fixtures for integration tests."""

import contextlib
import os
import socket
import subprocess
import time
from collections.abc import AsyncGenerator, Generator
from typing import Any

import pytest
import pytest_asyncio
import requests
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.services.immich_client import ImmichClient


ADMIN_EMAIL = "admin@example.com"
ADMIN_PASSWORD = "admin-password-123"


def _get_free_port() -> int:
    """Find a free TCP port on localhost."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _docker_available() -> bool:
    try:
        subprocess.run(
            ["docker", "info"],
            capture_output=True,
            check=True,
            timeout=10,
        )
        return True
    except Exception:
        return False


@pytest.fixture(scope="session")
def immich_stack() -> Generator[str, None, None]:
    external = os.environ.get("IMMICH_TEST_API_BASE")
    if external:
        api_base = external if external.endswith("/") else external + "/"
        deadline = time.time() + 120
        last_error = ""
        while time.time() < deadline:
            try:
                resp = requests.get(f"{api_base}server/ping", timeout=5)
                if resp.status_code == 200:
                    break
            except Exception as e:
                last_error = str(e)
            time.sleep(2)
        else:
            pytest.fail(
                f"External Immich at {api_base} not reachable within 120s: {last_error}"
            )
        yield api_base
        return

    if not _docker_available():
        pytest.skip("Docker not available")

    compose_file = os.path.join(os.path.dirname(__file__), "docker-compose.test.yml")
    port = _get_free_port()
    project = "immich-convert-test"
    env = {**os.environ, "IMMICH_TEST_PORT": str(port), "COMPOSE_PROJECT_NAME": project}

    # Tear down any stale resources first
    subprocess.run(
        ["docker", "compose", "-f", compose_file, "-p", project, "down", "-v"],
        capture_output=True,
        env=env,
    )
    with contextlib.suppress(subprocess.CalledProcessError):
        subprocess.run(
            ["docker", "network", "rm", "immich-test-net"],
            capture_output=True,
            check=True,
        )

    # Start stack
    subprocess.run(
        ["docker", "compose", "-f", compose_file, "-p", project, "up", "-d"],
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )

    api_base = f"http://127.0.0.1:{port}/api/"

    # Poll until healthy
    deadline = time.time() + 120
    last_error = ""
    while time.time() < deadline:
        try:
            resp = requests.get(f"{api_base}server/ping", timeout=5)
            if resp.status_code == 200:
                break
        except Exception as e:
            last_error = str(e)
        time.sleep(5)
    else:
        # Collect logs for debugging
        logs = subprocess.run(
            ["docker", "logs", "immich-test-server"],
            capture_output=True,
            text=True,
        )
        subprocess.run(
            ["docker", "compose", "-f", compose_file, "-p", project, "down", "-v"],
            capture_output=True,
            env=env,
        )
        pytest.fail(
            f"Immich server did not become healthy within 120s.\n"
            f"Last error: {last_error}\n"
            f"Server logs:\n{logs.stdout}\n{logs.stderr}"
        )

    yield api_base

    # Teardown
    subprocess.run(
        ["docker", "compose", "-f", compose_file, "-p", project, "down", "-v"],
        capture_output=True,
        env=env,
    )
    with contextlib.suppress(subprocess.CalledProcessError):
        subprocess.run(
            ["docker", "network", "rm", "immich-test-net"],
            capture_output=True,
            check=True,
        )


@pytest.fixture(scope="session")
def admin_client(immich_stack: str) -> ImmichClient:
    api_base = immich_stack
    admin_email = ADMIN_EMAIL
    admin_password = ADMIN_PASSWORD

    # Sign up admin
    signup_resp = requests.post(
        f"{api_base}auth/admin-sign-up",
        json={
            "email": admin_email,
            "password": admin_password,
            "name": "Admin",
        },
        timeout=10,
    )
    if signup_resp.status_code not in (200, 201):
        # Admin may already exist; try logging in
        pass

    # Login
    login_resp = requests.post(
        f"{api_base}auth/login",
        json={"email": admin_email, "password": admin_password},
        timeout=10,
    )
    login_resp.raise_for_status()
    access_token = login_resp.json()["accessToken"]

    # Create API key
    key_resp = requests.post(
        f"{api_base}api-keys",
        json={"name": "integration-tests", "permissions": ["all"]},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=10,
    )
    key_resp.raise_for_status()
    api_key = key_resp.json()["secret"]

    return ImmichClient(api_base=api_base, api_key=api_key)


@pytest.fixture(scope="session")
def seeded_library(admin_client: ImmichClient, tmp_path_factory: Any) -> dict[str, Any]:
    from .seeder import seed_library

    return seed_library(admin_client, tmp_path_factory)


@pytest.fixture(scope="session")
def upload_fault_api_base(immich_stack: str) -> Generator[str, None, None]:
    """Yield the URL of an nginx sidecar that returns 503 on POST /api/assets.
    The sidecar must already be running on the `immich-test-net` network under
    the container name `immich-test-upload-fault` (CI brings it up from the
    host; see tests/integration/upload-fault-compose.yml). Skipped cleanly if
    the sidecar isn't reachable from this process."""
    proxy_host = "immich-test-upload-fault"
    api_base = f"http://{proxy_host}:2283/api/"

    deadline = time.time() + 30
    last_error = ""
    while time.time() < deadline:
        try:
            resp = requests.get(f"{api_base}server/ping", timeout=3)
            if resp.status_code == 200:
                break
        except Exception as e:
            last_error = str(e)
        time.sleep(2)
    else:
        pytest.skip(f"upload-fault sidecar not reachable: {last_error}")

    yield api_base


@pytest_asyncio.fixture
async def gui_client(admin_client: ImmichClient) -> AsyncGenerator[AsyncClient, None]:
    """An httpx AsyncClient wired to our own FastAPI app, running its full
    lifespan (so the run queue worker actually processes runs), pointed at
    the real seeded Immich instance via admin_client's credentials."""
    import app.main as main_mod
    from app.database import AsyncSessionLocal, init_db
    from app.models.settings import SETTINGS_ROW_ID
    from app.models.settings import Settings as SettingsRow

    await init_db()
    async with AsyncSessionLocal() as db:
        await db.execute(delete(SettingsRow))
        db.add(
            SettingsRow(
                id=SETTINGS_ROW_ID,
                immich_api_base=admin_client.api_base,
                immich_api_key=admin_client.api_key,
                asset_types="IMAGE,VIDEO",
            )
        )
        await db.commit()

    async with main_mod.app.router.lifespan_context(main_mod.app):
        transport = ASGITransport(app=main_mod.app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
