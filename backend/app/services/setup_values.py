"""Deployment settings that can be chosen on the setup page instead of set as
environment variables, so a new deployment needs only its keys (DECISIONS.md
#15). Each value is read from its environment variable first and from the
`setup_values` table otherwise; the setup page writes only the table.

Only non-key settings, plus a *testnet* wallet seed the setup page generated
(worthless test XRP), are stored here. Real keys stay in the environment.
"""

from sqlalchemy.orm import Session, sessionmaker

from app.config import ConfigurationError, Settings
from app.db import get_sessionmaker
from app.models import SetupValue

DASHBOARD_ROOT_FOLDER_ID = "box_dashboard_root_folder_id"
XRPL_TESTNET_WALLET_SEED = "xrpl_testnet_wallet_seed"


def get_stored(key: str, session_factory: sessionmaker[Session] | None = None) -> str | None:
    with (session_factory or get_sessionmaker())() as db:
        row = db.get(SetupValue, key)
        return row.value if row else None


def store(key: str, value: str, session_factory: sessionmaker[Session] | None = None) -> None:
    with (session_factory or get_sessionmaker())() as db:
        db.merge(SetupValue(key=key, value=value))
        db.commit()


def dashboard_root_folder_id(settings: Settings) -> str | None:
    return settings.box_dashboard_root_folder_id or get_stored(DASHBOARD_ROOT_FOLDER_ID)


def require_dashboard_root_folder_id(settings: Settings) -> str:
    root_id = dashboard_root_folder_id(settings)
    if not root_id:
        raise ConfigurationError(
            "No Dashboard root folder yet: choose one on the setup page "
            "or set BOX_DASHBOARD_ROOT_FOLDER_ID"
        )
    return root_id


def xrpl_testnet_wallet_seed(settings: Settings) -> str | None:
    return settings.xrpl_testnet_wallet_seed or get_stored(XRPL_TESTNET_WALLET_SEED)
