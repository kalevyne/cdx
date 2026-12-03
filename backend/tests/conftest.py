import os
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from box_sdk_gen import BoxAPIError
from fastapi.testclient import TestClient
from xrpl.wallet import Wallet

DASHBOARD_ROOT_ID = "100"

# Set before any test module imports app.main, which reads settings at import time.
os.environ.update(
    {
        "BOX_CLIENT_ID": "test-client-id",
        "BOX_CLIENT_SECRET": "test-client-secret",
        "BOX_DASHBOARD_ROOT_FOLDER_ID": DASHBOARD_ROOT_ID,
        "SESSION_SECRET": "test-session-secret",
        "FRONTEND_URL": "http://frontend.test",
    }
)
# XRPL starts unconfigured; tests that need it set these themselves.
for name in (
    "XRPL_TESTNET_WALLET_SEED",
    "XRPL_MAINNET_WALLET_SEED",
    "XRPL_RPC_URL",
    "XRPL_NETWORK",
):
    os.environ.pop(name, None)

from app.config import Settings  # noqa: E402

# Tests see only the environment above, never a developer's backend/.env.
Settings.model_config["env_file"] = None

from app.auth import require_user  # noqa: E402
from app.schemas.auth import SessionUser  # noqa: E402
from app.schemas.box import BoxFileMetadata, BoxFolder, BoxFolderRef  # noqa: E402
from app.services.xrpl_client import AnchorReceipt, WalletStatus  # noqa: E402

TEST_USER = SessionUser(box_user_id="u1", name="Ada Engineer", login="ada@berkeley.edu")


# A typical commit target folder: CDX (Dashboard root) > Zephyr > Battery > CAD.
BATTERY_CAD = BoxFolder(
    id="4",
    name="CAD",
    path=[
        BoxFolderRef(id=DASHBOARD_ROOT_ID, name="CDX"),
        BoxFolderRef(id="2", name="Zephyr"),
        BoxFolderRef(id="3", name="Battery"),
    ],
)


def post_cdx_commit(client, message="Initial pack layout", **extra_files):
    files = {"file": ("pack.step", b"pack-bytes", "application/octet-stream"), **extra_files}
    return client.post(
        "/api/cdx-commits", data={"folder_id": BATTERY_CAD.id, "message": message}, files=files
    )


def box_api_error(status_code: int) -> BoxAPIError:
    return BoxAPIError(
        request_info=MagicMock(), response_info=MagicMock(status_code=status_code), message="x"
    )


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    # A fresh SQLite file per test; the app's lifespan migrates it on startup.
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")

    from app.config import get_settings
    from app.db import get_engine, get_sessionmaker
    from app.services.xrpl_client import get_xrpl_client

    caches = (get_settings, get_engine, get_sessionmaker, get_xrpl_client)
    for cached in caches:
        cached.cache_clear()
    yield
    for cached in caches:
        cached.cache_clear()


class FakeXrpl:
    """Stands in for XrplClient: records anchors in memory like a tiny ledger."""

    def __init__(self) -> None:
        self.network = "testnet"
        self.is_configured = True
        self.fail_with: Exception | None = None
        self.ledger: dict[str, dict[str, str]] = {}
        self.wallet = Wallet.create()
        self.balance_xrp: Decimal | None = Decimal(100)

    def anchor(self, memos: dict[str, str]) -> AnchorReceipt:
        if self.fail_with:
            raise self.fail_with
        tx_hash = f"TX{len(self.ledger) + 1:062d}"
        self.ledger[tx_hash] = dict(memos)
        return AnchorReceipt(network=self.network, tx_hash=tx_hash, ledger_index=1000)

    def fetch_memos(self, tx_hash: str) -> dict[str, str]:
        return self.ledger[tx_hash]

    def configuration_problem(self) -> str | None:
        return None if self.is_configured else "No testnet wallet"

    def wallet_status(self) -> WalletStatus:
        return WalletStatus(
            address=self.wallet.address, balance_xrp=self.balance_xrp, reserve_xrp=Decimal(1)
        )

    def create_testnet_wallet(self) -> Wallet:
        return self.wallet


@pytest.fixture
def box_service_mock():
    return MagicMock()


@pytest.fixture
def box(box_service_mock):
    """Box mocked well enough to commit into BATTERY_CAD. Uploads are recorded
    as (folder_id, name, bytes) in `box.uploaded`, read when `upload_file` is
    called, since the request's upload file is closed afterwards."""
    box_service_mock.get_folder.return_value = BATTERY_CAD
    box_service_mock.ensure_folder.return_value = "design-reviews-folder"
    box_service_mock.uploaded = []

    def upload_file(folder_id, name, content, size):
        data = content.read()
        assert len(data) == size
        box_service_mock.uploaded.append((folder_id, name, data))
        return BoxFileMetadata(
            id=f"file-{name}", name=name, size=size, parent_id=folder_id, version_id="v1"
        )

    box_service_mock.upload_file.side_effect = upload_file
    return box_service_mock


@pytest.fixture
def fake_xrpl():
    return FakeXrpl()


@pytest.fixture
def client(box_service_mock, fake_xrpl):
    """A TestClient logged in as TEST_USER, with Box and XRPL faked out."""
    from app.main import app
    from app.services.box_client import get_box_service
    from app.services.xrpl_client import get_xrpl_client

    app.dependency_overrides[get_box_service] = lambda: box_service_mock
    app.dependency_overrides[get_xrpl_client] = lambda: fake_xrpl
    app.dependency_overrides[require_user] = lambda: TEST_USER
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def anonymous_client():
    """A TestClient with no logged-in engineer."""
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
