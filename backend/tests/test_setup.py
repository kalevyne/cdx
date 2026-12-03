from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest

from app.config import ConfigurationError, get_settings
from app.db import run_migrations
from app.schemas.box import BoxFolder, BoxFolderListing, BoxItem
from app.schemas.setup import CheckState
from app.services import setup, setup_values
from tests.conftest import DASHBOARD_ROOT_ID, TEST_USER

CODE = setup.setup_code(get_settings())


@pytest.fixture
def setup_client(client):
    """The API client with the setup page unlocked (redirects not followed)."""
    client.follow_redirects = False
    assert client.post("/api/setup/unlock", json={"code": CODE}).status_code == 204
    return client


@pytest.fixture
def no_root_in_env(monkeypatch):
    monkeypatch.delenv("BOX_DASHBOARD_ROOT_FOLDER_ID")
    get_settings.cache_clear()


@pytest.fixture
def connected_box(box_service_mock):
    box_service_mock.is_connected.return_value = True
    box_service_mock.get_current_user.return_value = TEST_USER
    box_service_mock.get_folder.return_value = BoxFolder(id=DASHBOARD_ROOT_ID, name="CDX")
    box_service_mock.list_folder.return_value = BoxFolderListing(
        id=DASHBOARD_ROOT_ID,
        name="CDX",
        items=[BoxItem(id="2", type="folder", name="Zephyr")],
    )
    return box_service_mock


def test_setup_code_is_stable_and_accepts_loose_formatting():
    settings = get_settings()

    assert CODE == setup.setup_code(settings)
    assert len(CODE) == 14 and CODE.count("-") == 2
    assert setup.code_matches(settings, CODE.lower().replace("-", ""))
    assert not setup.code_matches(settings, "AAAA-BBBB-CCCC")


def test_setup_routes_need_the_code(client):
    assert client.get("/api/setup/status").status_code == 403
    assert client.post("/api/setup/unlock", json={"code": "nope"}).status_code == 400
    assert client.get("/api/setup/status").status_code == 403


def test_engineer_login_alone_does_not_unlock_setup(client):
    # `client` is logged in as TEST_USER.
    assert client.put("/api/setup/dashboard-root", json={"folder_id": "5"}).status_code == 403


def test_lock_ends_setup_access(setup_client):
    setup_client.post("/api/setup/lock")

    assert setup_client.get("/api/setup/status").status_code == 403


def test_status_of_a_fresh_deployment(setup_client, box_service_mock, fake_xrpl, no_root_in_env):
    box_service_mock.is_connected.return_value = False
    fake_xrpl.is_configured = False

    status = setup_client.get("/api/setup/status").json()

    assert status["ready"] is False
    assert status["box_app"]["redirect_uris"] == [
        "http://127.0.0.1:8000/api/box/oauth/callback",
        "http://127.0.0.1:8000/api/auth/callback",
    ]
    for check in ("box_connection", "dashboard_root", "folder_layout", "xrpl"):
        assert status[check]["state"] == "missing", check
    assert status["xrpl"]["can_generate_wallet"] is True
    assert status["database"]["state"] == "ok"
    assert setup_client.get("/api/status").json()["needs_setup"] is True


def test_status_of_a_ready_deployment(setup_client, connected_box, fake_xrpl):
    status = setup_client.get("/api/setup/status").json()

    assert status["ready"] is True
    assert status["box_connection"]["account"]["login"] == TEST_USER.login
    assert status["dashboard_root"]["source"] == "environment"
    assert status["folder_layout"]["vehicles"] == [{"id": "2", "name": "Zephyr"}]
    assert status["xrpl"]["address"] == fake_xrpl.wallet.address
    assert status["xrpl"]["explorer_url"].endswith(f"/accounts/{fake_xrpl.wallet.address}")
    assert Decimal(status["xrpl"]["spendable_xrp"]) == 99


@pytest.mark.parametrize(("balance", "detail"), [(None, "isn't funded"), (Decimal("1.05"), "top")])
def test_unfunded_or_low_wallet_is_an_error(
    setup_client, connected_box, fake_xrpl, balance, detail
):
    fake_xrpl.balance_xrp = balance

    xrpl = setup_client.get("/api/setup/status").json()["xrpl"]

    assert xrpl["state"] == "error"
    assert detail in xrpl["detail"]


def test_deployed_sqlite_is_an_error(monkeypatch):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    get_settings.cache_clear()

    check = setup._check_database(get_settings())

    assert check.state == CheckState.ERROR
    assert "Postgres" in check.detail


def test_choose_existing_dashboard_root(setup_client, box_service_mock, no_root_in_env):
    box_service_mock.browse_for_setup.return_value = BoxFolderListing(
        id="55", name="CalSol CDX", items=[]
    )

    response = setup_client.put("/api/setup/dashboard-root", json={"folder_id": "55"})

    assert response.json() == {"id": "55", "name": "CalSol CDX"}
    assert setup_values.dashboard_root_folder_id(get_settings()) == "55"


def test_create_dashboard_root_under_all_files(setup_client, box_service_mock, no_root_in_env):
    box_service_mock.ensure_folder.return_value = "77"
    box_service_mock.browse_for_setup.return_value = BoxFolderListing(id="77", name="CDX", items=[])

    response = setup_client.put("/api/setup/dashboard-root", json={"create_name": " CDX "})

    assert response.json()["id"] == "77"
    box_service_mock.ensure_folder.assert_called_once_with("0", "CDX")


def test_all_files_itself_is_not_a_dashboard_root(setup_client, no_root_in_env):
    response = setup_client.put("/api/setup/dashboard-root", json={"folder_id": "0"})

    assert response.status_code == 400


def test_dashboard_root_from_environment_cannot_be_changed_here(setup_client):
    response = setup_client.put("/api/setup/dashboard-root", json={"folder_id": "55"})

    assert response.status_code == 409


def test_create_vehicle_layout(setup_client, box_service_mock):
    box_service_mock.ensure_folder.side_effect = lambda parent, name: f"{parent}/{name}"

    response = setup_client.post("/api/setup/vehicles", json={"name": "Zephyr"})

    assert response.status_code == 201
    assert response.json() == {"id": f"{DASHBOARD_ROOT_ID}/Zephyr", "name": "Zephyr"}
    created = {call.args for call in box_service_mock.ensure_folder.call_args_list}
    assert (f"{DASHBOARD_ROOT_ID}/Zephyr/Battery", "CAD") in created


def test_generate_testnet_wallet_once(setup_client, fake_xrpl):
    fake_xrpl.is_configured = False

    response = setup_client.post("/api/setup/xrpl/wallet")

    assert response.json() == {"address": fake_xrpl.wallet.address}
    assert setup_values.xrpl_testnet_wallet_seed(get_settings()) == fake_xrpl.wallet.seed
    assert setup_client.post("/api/setup/xrpl/wallet").status_code == 409


def test_no_wallet_generation_on_mainnet(setup_client, fake_xrpl):
    fake_xrpl.network = "mainnet"

    assert setup_client.post("/api/setup/xrpl/wallet").status_code == 409


def test_box_connect_round_trip(setup_client, monkeypatch):
    connected = []
    monkeypatch.setattr(setup, "connect_box", lambda settings, code: connected.append(code))

    redirect = setup_client.get("/api/setup/box/connect")
    query = parse_qs(urlparse(redirect.headers["location"]).query)
    callback = setup_client.get(
        "/api/box/oauth/callback", params={"code": "c", "state": query["state"][0]}
    )

    assert query["redirect_uri"] == ["http://127.0.0.1:8000/api/box/oauth/callback"]
    assert callback.headers["location"] == "http://frontend.test/setup?box=connected"
    assert connected == ["c"]


def test_box_callback_with_wrong_state_is_refused(setup_client, monkeypatch):
    monkeypatch.setattr(setup, "connect_box", lambda settings, code: pytest.fail("connected"))
    setup_client.get("/api/setup/box/connect")

    callback = setup_client.get("/api/box/oauth/callback", params={"code": "c", "state": "x"})

    assert callback.headers["location"].endswith("box_error=cancelled")


def test_box_callback_needs_setup_access(client):
    client.follow_redirects = False

    callback = client.get("/api/box/oauth/callback", params={"code": "c", "state": "x"})

    assert callback.headers["location"].endswith("box_error=locked")


def test_dashboard_root_from_setup_is_used_when_env_is_unset(no_root_in_env):
    run_migrations()
    setup_values.store(setup_values.DASHBOARD_ROOT_FOLDER_ID, "123")

    assert setup_values.require_dashboard_root_folder_id(get_settings()) == "123"


def test_missing_dashboard_root_says_where_to_set_it(no_root_in_env):
    run_migrations()
    with pytest.raises(ConfigurationError, match="setup page"):
        setup_values.require_dashboard_root_folder_id(get_settings())
