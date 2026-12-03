"""The setup page's API (app/services/setup.py, DECISIONS.md #15). Every route
except unlocking needs the setup code, entered once per browser session; the
engineer login doesn't grant it, since setup changes what CDX acts as."""

import secrets
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse

from app.config import Settings, get_settings
from app.schemas.box import BoxFolderListing, BoxFolderRef
from app.schemas.setup import DashboardRootChoice, SetupStatus, SetupUnlock, VehicleLayoutRequest
from app.services import setup
from app.services.box_client import BoxService, get_box_service
from app.services.xrpl_client import XrplClient, get_xrpl_client

_UNLOCKED_KEY = "setup_unlocked"
_STATE_KEY = "setup_box_state"


def require_setup_access(request: Request) -> None:
    if not request.session.get(_UNLOCKED_KEY):
        raise setup.SetupLockedError("Enter the setup code first")


router = APIRouter(prefix="/setup")
locked = APIRouter(prefix="/setup", dependencies=[Depends(require_setup_access)])


@router.post("/unlock", status_code=204)
def unlock(
    body: SetupUnlock, request: Request, settings: Settings = Depends(get_settings)
) -> Response:
    if not setup.code_matches(settings, body.code):
        raise setup.SetupFailedError("That isn't the setup code. It's printed in the server log.")
    request.session[_UNLOCKED_KEY] = True
    return Response(status_code=204)


@router.post("/lock", status_code=204)
def lock(request: Request) -> Response:
    request.session.pop(_UNLOCKED_KEY, None)
    return Response(status_code=204)


@locked.get("/status", response_model=SetupStatus)
def status(
    settings: Settings = Depends(get_settings),
    box: BoxService = Depends(get_box_service),
    xrpl: XrplClient = Depends(get_xrpl_client),
) -> SetupStatus:
    return setup.build_status(settings, box, xrpl)


@locked.get("/box/connect")
def connect_box(request: Request, settings: Settings = Depends(get_settings)) -> RedirectResponse:
    """Full-page redirect to Box's consent screen; Box returns to /api/box/oauth/callback."""
    state = secrets.token_urlsafe(24)
    request.session[_STATE_KEY] = state
    return RedirectResponse(setup.box_authorize_url(settings, state))


@locked.get("/box/folders/{folder_id}", response_model=BoxFolderListing)
def browse_box(folder_id: str, box: BoxService = Depends(get_box_service)) -> BoxFolderListing:
    """Folders the connected account can see, for choosing the Dashboard root
    ("0" is All Files)."""
    return box.browse_for_setup(folder_id)


@locked.put("/dashboard-root", response_model=BoxFolderRef)
def choose_dashboard_root(
    body: DashboardRootChoice,
    settings: Settings = Depends(get_settings),
    box: BoxService = Depends(get_box_service),
) -> BoxFolderRef:
    return setup.choose_dashboard_root(
        settings, box, folder_id=body.folder_id, create_name=body.create_name
    )


@locked.post("/vehicles", response_model=BoxFolderRef, status_code=201)
def create_vehicle(
    body: VehicleLayoutRequest,
    settings: Settings = Depends(get_settings),
    box: BoxService = Depends(get_box_service),
) -> BoxFolderRef:
    """Create (or complete) <root>/<vehicle>/<Subsystem>/{CAD, Design Reviews}."""
    return setup.create_vehicle_layout(settings, box, body.name)


@locked.post("/xrpl/wallet", status_code=201)
def generate_wallet(
    settings: Settings = Depends(get_settings), xrpl: XrplClient = Depends(get_xrpl_client)
) -> dict[str, str]:
    """Create a testnet wallet funded by the public faucet (testnet only)."""
    return {"address": setup.generate_testnet_wallet(settings, xrpl)}


# Box sends the browser here after the consent screen; the path is BOX_REDIRECT_URI's.
callback_router = APIRouter()


@callback_router.get("/box/oauth/callback")
def box_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    # A browser navigation, so problems go back to the setup page, not as JSON.
    if not request.session.get(_UNLOCKED_KEY):
        return _back_to_setup(settings, box_error="locked")
    expected_state = request.session.pop(_STATE_KEY, None)
    if not code or not state or state != expected_state:
        return _back_to_setup(settings, box_error="cancelled")
    try:
        setup.connect_box(settings, code)
    except setup.SetupFailedError:
        return _back_to_setup(settings, box_error="failed")
    return _back_to_setup(settings, box="connected")


def _back_to_setup(settings: Settings, **query: str) -> RedirectResponse:
    return RedirectResponse(f"{settings.frontend_url}/setup?{urlencode(query)}", status_code=303)
