"""XRPL access: anchoring memos in a transaction, and reading them back.

Anchors are `AccountSet` transactions that change nothing on the account and
carry CDX's data in `Memo` fields (DECISIONS.md #12), so one funded wallet is
the only XRPL key a deployment needs and each anchor costs just the network
fee. Memo contents are stored as hex-encoded UTF-8 text, so public explorers
show the SHA-256 as readable text. Verification reads memos from any
transaction type, so anchors made earlier as 1-drop Payments still verify.

The network is configuration: testnet by default, mainnet once
XRPL_NETWORK=mainnet and XRPL_MAINNET_WALLET_SEED are set (DECISIONS.md #6).
"""

import threading
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

from xrpl.clients import JsonRpcClient
from xrpl.core.addresscodec import XRPLAddressCodecException
from xrpl.models import AccountInfo, AccountSet, Memo, ServerState, Tx
from xrpl.transaction import submit_and_wait
from xrpl.utils import drops_to_xrp, hex_to_str, str_to_hex
from xrpl.wallet import Wallet, generate_faucet_wallet

from app.config import Settings, get_settings
from app.services.setup_values import xrpl_testnet_wallet_seed

_RPC_URLS = {
    "testnet": "https://s.altnet.rippletest.net:51234/",
    "mainnet": "https://s1.ripple.com:51234/",
}
_EXPLORER_TX_URLS = {
    "testnet": "https://testnet.xrpl.org/transactions/{tx_hash}",
    "mainnet": "https://livenet.xrpl.org/transactions/{tx_hash}",
}
_EXPLORER_ACCOUNT_URLS = {
    "testnet": "https://testnet.xrpl.org/accounts/{address}",
    "mainnet": "https://livenet.xrpl.org/accounts/{address}",
}
_SEED_SETTING = {"testnet": "XRPL_TESTNET_WALLET_SEED", "mainnet": "XRPL_MAINNET_WALLET_SEED"}


class XrplError(Exception):
    """The ledger rejected or couldn't process a request."""


class XrplNotConfiguredError(XrplError):
    """Anchoring isn't set up: no wallet for the configured network."""


@dataclass(frozen=True)
class AnchorReceipt:
    network: str
    tx_hash: str
    ledger_index: int


@dataclass(frozen=True)
class WalletStatus:
    """The anchoring wallet as the ledger sees it. `balance_xrp` is None when
    the account doesn't exist on the ledger yet (never funded)."""

    address: str
    balance_xrp: Decimal | None
    reserve_xrp: Decimal

    @property
    def spendable_xrp(self) -> Decimal:
        """What's left for fees: XRPL keeps the base reserve locked."""
        return max((self.balance_xrp or Decimal(0)) - self.reserve_xrp, Decimal(0))


def explorer_tx_url(network: str, tx_hash: str) -> str | None:
    template = _EXPLORER_TX_URLS.get(network)
    return template.format(tx_hash=tx_hash) if template else None


def explorer_account_url(network: str, address: str) -> str | None:
    template = _EXPLORER_ACCOUNT_URLS.get(network)
    return template.format(address=address) if template else None


class XrplClient:
    # One anchor at a time: concurrent submits from one account would race for
    # the same account Sequence number.
    _submit_lock = threading.Lock()

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.network = settings.xrpl_network

    @property
    def is_configured(self) -> bool:
        return self.configuration_problem() is None

    def configuration_problem(self) -> str | None:
        """Why anchoring can't run, in words an operator can act on; None if it can."""
        seed = self._seed()
        if not seed:
            if self.network == "testnet":
                return (
                    "No testnet wallet: generate one on the setup page "
                    "or set XRPL_TESTNET_WALLET_SEED"
                )
            return "XRPL_MAINNET_WALLET_SEED is not set"
        try:
            Wallet.from_seed(seed)
        except (XRPLAddressCodecException, ValueError):
            return f"{_SEED_SETTING[self.network]} isn't a valid XRPL seed"
        return None

    def anchor(self, memos: dict[str, str]) -> AnchorReceipt:
        """Submit an AccountSet carrying `memos` ({type: text}) and wait for validation."""
        wallet = self._wallet()
        transaction = AccountSet(
            account=wallet.address,
            memos=[
                Memo(memo_type=str_to_hex(memo_type), memo_data=str_to_hex(data))
                for memo_type, data in memos.items()
            ],
        )
        try:
            with self._submit_lock:
                result = submit_and_wait(transaction, self._rpc_client(), wallet).result
        except Exception as exc:  # xrpl-py raises several unrelated exception types
            raise XrplError(f"XRPL submission failed: {exc}") from exc

        outcome = result.get("meta", {}).get("TransactionResult")
        if outcome != "tesSUCCESS":
            raise XrplError(f"XRPL rejected the anchor transaction: {outcome}")
        return AnchorReceipt(
            network=self.network, tx_hash=result["hash"], ledger_index=result["ledger_index"]
        )

    def fetch_memos(self, tx_hash: str) -> dict[str, str]:
        """The memos ({type: text}) of a validated transaction."""
        result = self._request(Tx(transaction=tx_hash), f"Transaction {tx_hash} not found")
        if not result.get("validated"):
            raise XrplError(f"Transaction {tx_hash} isn't validated yet")
        tx_json = result.get("tx_json", result)  # API v2 nests fields under tx_json
        memos = {}
        for entry in tx_json.get("Memos", []):
            memo = entry.get("Memo", {})
            if "MemoType" in memo:
                memos[hex_to_str(memo["MemoType"])] = hex_to_str(memo.get("MemoData", ""))
        return memos

    def wallet_status(self) -> WalletStatus:
        """The anchoring wallet's address, balance and the ledger's base reserve."""
        wallet = self._wallet()
        state = self._request(ServerState(), "Couldn't read the ledger's server state")
        reserve = drops_to_xrp(str(state["state"]["validated_ledger"]["reserve_base"]))
        try:
            account = self._request(
                AccountInfo(account=wallet.address, ledger_index="validated"),
                "account lookup failed",
            )
        except XrplError as exc:
            if "actNotFound" in str(exc):
                return WalletStatus(address=wallet.address, balance_xrp=None, reserve_xrp=reserve)
            raise
        balance = drops_to_xrp(account["account_data"]["Balance"])
        return WalletStatus(address=wallet.address, balance_xrp=balance, reserve_xrp=reserve)

    def create_testnet_wallet(self) -> Wallet:
        """A new wallet funded with test XRP by the public testnet faucet."""
        if self.network != "testnet":
            raise XrplError("Wallets can only be generated on testnet; mainnet needs a real seed")
        try:
            return generate_faucet_wallet(self._rpc_client())
        except Exception as exc:  # faucet HTTP errors and XRPLFaucetException
            raise XrplError(f"The testnet faucet couldn't fund a wallet: {exc}") from exc

    def _seed(self) -> str | None:
        if self.network == "mainnet":
            return self._settings.xrpl_mainnet_wallet_seed
        return xrpl_testnet_wallet_seed(self._settings)

    def _wallet(self) -> Wallet:
        problem = self.configuration_problem()
        if problem:
            raise XrplNotConfiguredError(problem)
        return Wallet.from_seed(self._seed())

    def _request(self, request, failure: str) -> dict:
        try:
            response = self._rpc_client().request(request)
        except Exception as exc:
            raise XrplError(f"Couldn't reach the XRP Ledger: {exc}") from exc
        if not response.is_successful():
            error = response.result.get("error", "unknown error")
            raise XrplError(f"{failure} ({error})")
        return response.result

    def _rpc_client(self) -> JsonRpcClient:
        return JsonRpcClient(self._settings.xrpl_rpc_url or _RPC_URLS[self.network])


@lru_cache
def get_xrpl_client() -> XrplClient:
    return XrplClient(get_settings())
