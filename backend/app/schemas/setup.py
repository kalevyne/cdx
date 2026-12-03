from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.auth import SessionUser
from app.schemas.box import BoxFolderRef


class CheckState(StrEnum):
    OK = "ok"
    MISSING = "missing"  # Not set up yet: the setup page can do it.
    ERROR = "error"  # Set up, but not working (Box refused, wallet unfunded, ...).


class SetupCheck(BaseModel):
    state: CheckState
    detail: str


class BoxAppCheck(SetupCheck):
    # Both must be registered as Redirect URIs on the Box app.
    redirect_uris: list[str]


class BoxConnectionCheck(SetupCheck):
    account: SessionUser | None = None


class DashboardRootCheck(SetupCheck):
    folder: BoxFolderRef | None = None
    # "environment": BOX_DASHBOARD_ROOT_FOLDER_ID (can't be changed here).
    source: Literal["environment", "setup"] | None = None


class FolderLayoutCheck(SetupCheck):
    vehicles: list[BoxFolderRef] = []


class XrplCheck(SetupCheck):
    network: str
    address: str | None = None
    balance_xrp: Decimal | None = None
    spendable_xrp: Decimal | None = None
    # The wallet on the public XRPL explorer.
    explorer_url: str | None = None
    # Whether the setup page may generate a testnet wallet (no seed configured).
    can_generate_wallet: bool = False


class DatabaseCheck(SetupCheck):
    dialect: str


class SetupStatus(BaseModel):
    """The setup checklist. `ready` means every check is OK."""

    ready: bool
    box_app: BoxAppCheck
    box_connection: BoxConnectionCheck
    dashboard_root: DashboardRootCheck
    folder_layout: FolderLayoutCheck
    xrpl: XrplCheck
    database: DatabaseCheck


class SetupUnlock(BaseModel):
    code: str


class DashboardRootChoice(BaseModel):
    """Use an existing folder (`folder_id`) or create one under All Files (`create_name`)."""

    folder_id: str | None = None
    create_name: str | None = Field(default=None, min_length=1, max_length=255)


class VehicleLayoutRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
