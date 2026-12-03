"""First-time setup of a deployment, after which it only needs its keys
(DECISIONS.md #15): connect the backend's Box account, choose the Dashboard
root folder, create the vehicle folder layout, and get an XRPL wallet.

The setup page (app/routers/setup.py) and `python -m scripts.doctor` both
build their checklist from `build_status`. The page is unlocked with a setup
code derived from SESSION_SECRET, which the server prints at startup, so only
whoever can read the server's settings or logs can change the setup.
"""

import base64
import hashlib
import hmac
import logging
from decimal import Decimal

from box_sdk_gen import BoxSDKError, GetAuthorizeUrlOptions, InMemoryTokenStorage
from sqlalchemy.engine import make_url

from app.config import Settings
from app.schemas.box import BoxFolderRef
from app.schemas.setup import (
    BoxAppCheck,
    BoxConnectionCheck,
    CheckState,
    DashboardRootCheck,
    DatabaseCheck,
    FolderLayoutCheck,
    SetupStatus,
    XrplCheck,
)
from app.services import setup_values
from app.services.box_client import (
    BoxNotFoundError,
    BoxService,
    BoxServiceError,
    make_box_oauth,
)
from app.services.box_token_storage import make_backend_token_storage
from app.services.folder_layout import ensure_vehicle_layout
from app.services.xrpl_client import XrplClient, XrplError, explorer_account_url

logger = logging.getLogger(__name__)

# Box's ID for the account's "All Files" folder.
BOX_ALL_FILES_FOLDER_ID = "0"
# Below this, the wallet can't pay for many more anchors (each costs ~0.00001 XRP).
_LOW_SPENDABLE_XRP = Decimal("0.1")


class SetupLockedError(Exception):
    """The request needs the setup code first."""


class SetupConflictError(Exception):
    """The change can't be made here (e.g. the value comes from an environment variable)."""


class SetupFailedError(Exception):
    """A setup step failed in a way the operator can fix (wrong code, Box refused)."""


def setup_code(settings: Settings) -> str:
    """The code that unlocks the setup page: stable across restarts and server
    processes, and only derivable by someone holding SESSION_SECRET."""
    digest = hmac.new(settings.session_secret.encode(), b"cdx-setup-code", hashlib.sha256)
    code = base64.b32encode(digest.digest()).decode()[:12]
    return "-".join(code[i : i + 4] for i in range(0, 12, 4))


def code_matches(settings: Settings, code: str) -> bool:
    normalized = code.strip().upper().replace(" ", "")
    if "-" not in normalized and len(normalized) == 12:
        normalized = "-".join(normalized[i : i + 4] for i in range(0, 12, 4))
    return hmac.compare_digest(normalized, setup_code(settings))


def needs_setup(settings: Settings, box: BoxService, xrpl: XrplClient) -> bool:
    """A cheap check (no Box or XRPL calls) for whether setup is unfinished, so
    the login page can point to it."""
    return not (
        box.is_connected()
        and setup_values.dashboard_root_folder_id(settings)
        and xrpl.is_configured
    )


def box_authorize_url(settings: Settings, state: str) -> str:
    """Box's consent page for connecting the backend's own Box account."""
    auth = make_box_oauth(settings, InMemoryTokenStorage())
    return auth.get_authorize_url(
        options=GetAuthorizeUrlOptions(redirect_uri=settings.box_redirect_uri, state=state)
    )


def connect_box(settings: Settings, code: str) -> None:
    """Finish the backend's Box authorization: the token is stored wherever
    BOX_TOKEN_STORAGE says, where BoxService picks it up on its next call."""
    auth = make_box_oauth(settings, make_backend_token_storage(settings))
    try:
        auth.get_tokens_authorization_code_grant(code)
    except BoxSDKError as exc:
        raise SetupFailedError(f"Box didn't accept the authorization: {exc}") from exc


def choose_dashboard_root(
    settings: Settings, box: BoxService, *, folder_id: str | None, create_name: str | None
) -> BoxFolderRef:
    if settings.box_dashboard_root_folder_id:
        raise SetupConflictError(
            "BOX_DASHBOARD_ROOT_FOLDER_ID is set in the environment; change it there"
        )
    if create_name:
        folder_id = box.ensure_folder(BOX_ALL_FILES_FOLDER_ID, create_name.strip())
    if not folder_id or folder_id == BOX_ALL_FILES_FOLDER_ID:
        raise SetupFailedError("Choose a folder (not All Files itself) or name a new one")
    folder = box.browse_for_setup(folder_id)
    setup_values.store(setup_values.DASHBOARD_ROOT_FOLDER_ID, folder.id)
    return BoxFolderRef(id=folder.id, name=folder.name)


def create_vehicle_layout(settings: Settings, box: BoxService, vehicle: str) -> BoxFolderRef:
    """Create (or complete) the folder layout for one vehicle; safe to repeat."""
    root_id = setup_values.require_dashboard_root_folder_id(settings)
    name = vehicle.strip()
    ensure_vehicle_layout(box, root_id, name)
    return BoxFolderRef(id=box.ensure_folder(root_id, name), name=name)


def generate_testnet_wallet(settings: Settings, xrpl: XrplClient) -> str:
    """Create and fund a testnet wallet and keep its seed in the database.
    Returns the new address. Never replaces a wallet that's already set up."""
    if xrpl.network != "testnet":
        raise SetupConflictError("Mainnet needs a real funded seed in XRPL_MAINNET_WALLET_SEED")
    if setup_values.xrpl_testnet_wallet_seed(settings):
        raise SetupConflictError("A testnet wallet is already set up")
    wallet = xrpl.create_testnet_wallet()
    setup_values.store(setup_values.XRPL_TESTNET_WALLET_SEED, wallet.seed)
    logger.warning("Generated and funded testnet wallet %s", wallet.address)
    return wallet.address


def build_status(settings: Settings, box: BoxService, xrpl: XrplClient) -> SetupStatus:
    """The full checklist, with live checks against Box and the ledger."""
    box_connection = _check_box_connection(box)
    dashboard_root = _check_dashboard_root(settings, box, box_connection.state)
    folder_layout = _check_folder_layout(box, dashboard_root)
    checks = {
        "box_app": BoxAppCheck(
            state=CheckState.OK,
            detail="Client ID and secret are set",
            redirect_uris=[settings.box_redirect_uri, settings.box_login_redirect_uri],
        ),
        "box_connection": box_connection,
        "dashboard_root": dashboard_root,
        "folder_layout": folder_layout,
        "xrpl": _check_xrpl(settings, xrpl),
        "database": _check_database(settings),
    }
    return SetupStatus(
        ready=all(check.state == CheckState.OK for check in checks.values()), **checks
    )


def _check_box_connection(box: BoxService) -> BoxConnectionCheck:
    if not box.is_connected():
        return BoxConnectionCheck(
            state=CheckState.MISSING, detail="Connect the Box account CDX will act as"
        )
    try:
        account = box.get_current_user()
    except (BoxServiceError, BoxNotFoundError, BoxSDKError) as exc:
        return BoxConnectionCheck(
            state=CheckState.ERROR, detail=f"Box rejected the saved connection: {exc}"
        )
    return BoxConnectionCheck(
        state=CheckState.OK, detail=f"Connected as {account.login}", account=account
    )


def _check_dashboard_root(
    settings: Settings, box: BoxService, box_state: CheckState
) -> DashboardRootCheck:
    root_id = setup_values.dashboard_root_folder_id(settings)
    source = "environment" if settings.box_dashboard_root_folder_id else "setup"
    if not root_id:
        return DashboardRootCheck(state=CheckState.MISSING, detail="Choose the Box folder CDX owns")
    if box_state != CheckState.OK:
        return DashboardRootCheck(
            state=CheckState.ERROR, detail="Can't check it until Box is connected", source=source
        )
    try:
        folder = box.get_folder(root_id)
    except (BoxServiceError, BoxNotFoundError) as exc:
        return DashboardRootCheck(
            state=CheckState.ERROR,
            detail=f"The connected Box account can't open folder {root_id}: {exc}",
            source=source,
        )
    return DashboardRootCheck(
        state=CheckState.OK,
        detail=f"{folder.name} (Box folder {folder.id})",
        folder=BoxFolderRef(id=folder.id, name=folder.name),
        source=source,
    )


def _check_folder_layout(box: BoxService, root: DashboardRootCheck) -> FolderLayoutCheck:
    if root.state != CheckState.OK or not root.folder:
        return FolderLayoutCheck(state=CheckState.MISSING, detail="Needs the Dashboard root first")
    try:
        listing = box.list_folder(root.folder.id)
    except (BoxServiceError, BoxNotFoundError) as exc:
        return FolderLayoutCheck(state=CheckState.ERROR, detail=f"Couldn't list vehicles: {exc}")
    vehicles = [BoxFolderRef(id=i.id, name=i.name) for i in listing.items if i.type == "folder"]
    if not vehicles:
        return FolderLayoutCheck(
            state=CheckState.MISSING, detail="Create the folders for your first vehicle"
        )
    names = ", ".join(v.name for v in vehicles)
    return FolderLayoutCheck(state=CheckState.OK, detail=f"Vehicles: {names}", vehicles=vehicles)


def _check_xrpl(settings: Settings, xrpl: XrplClient) -> XrplCheck:
    problem = xrpl.configuration_problem()
    if problem:
        return XrplCheck(
            state=CheckState.MISSING,
            detail=problem,
            network=xrpl.network,
            can_generate_wallet=xrpl.network == "testnet"
            and not setup_values.xrpl_testnet_wallet_seed(settings),
        )
    try:
        wallet = xrpl.wallet_status()
    except XrplError as exc:
        return XrplCheck(state=CheckState.ERROR, detail=str(exc), network=xrpl.network)
    check = XrplCheck(
        state=CheckState.OK,
        detail=f"{wallet.spendable_xrp} XRP available for anchoring",
        network=xrpl.network,
        address=wallet.address,
        balance_xrp=wallet.balance_xrp,
        spendable_xrp=wallet.spendable_xrp,
        explorer_url=explorer_account_url(xrpl.network, wallet.address),
    )
    if wallet.balance_xrp is None:
        return check.model_copy(
            update={
                "state": CheckState.ERROR,
                "detail": f"{wallet.address} isn't funded yet: send it some XRP",
            }
        )
    if wallet.spendable_xrp < _LOW_SPENDABLE_XRP:
        return check.model_copy(
            update={
                "state": CheckState.ERROR,
                "detail": f"Only {wallet.spendable_xrp} XRP left above the reserve: top it up",
            }
        )
    return check


def _check_database(settings: Settings) -> DatabaseCheck:
    dialect = make_url(settings.database_url).get_backend_name()
    if dialect == "sqlite" and settings.session_cookie_secure:
        # session_cookie_secure is how the app knows it's deployed over HTTPS.
        return DatabaseCheck(
            state=CheckState.ERROR,
            dialect=dialect,
            detail="Deployed with SQLite: data is lost whenever the server's disk is reset. "
            "Set DATABASE_URL to a Postgres database",
        )
    names = {"sqlite": "SQLite (local file)", "postgresql": "PostgreSQL"}
    return DatabaseCheck(state=CheckState.OK, dialect=dialect, detail=names.get(dialect, dialect))
