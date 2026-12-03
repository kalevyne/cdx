from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from xrpl.utils import str_to_hex
from xrpl.wallet import Wallet

from app.config import get_settings
from app.db import run_migrations
from app.services import setup_values, xrpl_client
from app.services.xrpl_client import XrplClient, XrplError, XrplNotConfiguredError

WALLET = Wallet.create()


@pytest.fixture(autouse=True)
def _migrated():
    # Testnet seeds can come from the setup_values table.
    run_migrations()


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("XRPL_TESTNET_WALLET_SEED", WALLET.seed)
    get_settings.cache_clear()
    return XrplClient(get_settings())


def _submit_result(outcome: str = "tesSUCCESS") -> MagicMock:
    return MagicMock(
        result={"hash": "ABC", "ledger_index": 42, "meta": {"TransactionResult": outcome}}
    )


def _fake_rpc(monkeypatch, responses: dict[str, dict]) -> MagicMock:
    """A JSON-RPC client answering by request method; an "error" key fails it."""

    def request(req):
        result = responses[req.method.value]
        response = MagicMock(result=result)
        response.is_successful.return_value = "error" not in result
        return response

    rpc = MagicMock()
    rpc.request.side_effect = request
    monkeypatch.setattr(xrpl_client, "JsonRpcClient", lambda url: rpc)
    return rpc


def test_anchor_sends_account_set_with_hex_memos_and_no_destination(configured, monkeypatch):
    submit = MagicMock(return_value=_submit_result())
    monkeypatch.setattr(xrpl_client, "submit_and_wait", submit)

    receipt = configured.anchor({"cdx/sha256": "ab" * 32})

    transaction = submit.call_args.args[0]
    assert transaction.transaction_type == "AccountSet"
    assert transaction.account == WALLET.address
    assert transaction.set_flag is None and transaction.clear_flag is None
    assert transaction.memos[0].memo_type == str_to_hex("cdx/sha256")
    assert transaction.memos[0].memo_data == str_to_hex("ab" * 32)
    assert (receipt.network, receipt.tx_hash, receipt.ledger_index) == ("testnet", "ABC", 42)


def test_anchor_rejected_by_ledger_raises(configured, monkeypatch):
    monkeypatch.setattr(
        xrpl_client, "submit_and_wait", MagicMock(return_value=_submit_result("tecNO_PERMISSION"))
    )

    with pytest.raises(XrplError, match="tecNO_PERMISSION"):
        configured.anchor({"cdx/sha256": "x"})


def test_unconfigured_client_refuses_to_anchor():
    client = XrplClient(get_settings())

    assert client.is_configured is False
    with pytest.raises(XrplNotConfiguredError, match="setup page"):
        client.anchor({})


def test_invalid_seed_is_reported(monkeypatch):
    monkeypatch.setenv("XRPL_TESTNET_WALLET_SEED", "not-a-seed")
    get_settings.cache_clear()

    problem = XrplClient(get_settings()).configuration_problem()

    assert problem == "XRPL_TESTNET_WALLET_SEED isn't a valid XRPL seed"


def test_testnet_seed_can_come_from_setup(monkeypatch):
    setup_values.store(setup_values.XRPL_TESTNET_WALLET_SEED, WALLET.seed)

    assert XrplClient(get_settings()).is_configured is True


def test_mainnet_uses_only_its_own_seed(monkeypatch):
    monkeypatch.setenv("XRPL_NETWORK", "mainnet")
    monkeypatch.setenv("XRPL_TESTNET_WALLET_SEED", WALLET.seed)
    setup_values.store(setup_values.XRPL_TESTNET_WALLET_SEED, WALLET.seed)
    get_settings.cache_clear()

    with pytest.raises(XrplNotConfiguredError, match="XRPL_MAINNET_WALLET_SEED is not set"):
        XrplClient(get_settings()).anchor({})


def test_mainnet_anchors_once_its_seed_is_set(monkeypatch):
    monkeypatch.setenv("XRPL_NETWORK", "mainnet")
    monkeypatch.setenv("XRPL_MAINNET_WALLET_SEED", WALLET.seed)
    get_settings.cache_clear()
    submit = MagicMock(return_value=_submit_result())
    monkeypatch.setattr(xrpl_client, "submit_and_wait", submit)
    urls = []
    monkeypatch.setattr(xrpl_client, "JsonRpcClient", lambda url: urls.append(url))

    receipt = XrplClient(get_settings()).anchor({"cdx/sha256": "x"})

    assert receipt.network == "mainnet"
    assert urls == ["https://s1.ripple.com:51234/"]


def test_rpc_url_can_be_overridden(configured, monkeypatch):
    monkeypatch.setenv("XRPL_RPC_URL", "https://xrpl.example/")
    get_settings.cache_clear()
    urls = []
    monkeypatch.setattr(xrpl_client, "JsonRpcClient", lambda url: urls.append(url))
    monkeypatch.setattr(xrpl_client, "submit_and_wait", MagicMock(return_value=_submit_result()))

    XrplClient(get_settings()).anchor({"cdx/sha256": "x"})

    assert urls == ["https://xrpl.example/"]


def test_fetch_memos_decodes_validated_transaction(configured, monkeypatch):
    _fake_rpc(
        monkeypatch,
        {
            "tx": {
                "validated": True,
                "tx_json": {
                    "Memos": [
                        {
                            "Memo": {
                                "MemoType": str_to_hex("cdx/sha256"),
                                "MemoData": str_to_hex("f00d"),
                            }
                        }
                    ]
                },
            }
        },
    )

    assert configured.fetch_memos("ABC") == {"cdx/sha256": "f00d"}


SERVER_STATE = {"state": {"validated_ledger": {"reserve_base": 1_000_000}}}


def test_wallet_status_reports_balance_and_spendable(configured, monkeypatch):
    _fake_rpc(
        monkeypatch,
        {"server_state": SERVER_STATE, "account_info": {"account_data": {"Balance": "12500000"}}},
    )

    status = configured.wallet_status()

    assert status.address == WALLET.address
    assert (status.balance_xrp, status.reserve_xrp) == (Decimal("12.5"), Decimal(1))
    assert status.spendable_xrp == Decimal("11.5")


def test_wallet_status_of_unfunded_account(configured, monkeypatch):
    _fake_rpc(
        monkeypatch,
        {"server_state": SERVER_STATE, "account_info": {"error": "actNotFound"}},
    )

    status = configured.wallet_status()

    assert status.balance_xrp is None
    assert status.spendable_xrp == 0


def test_create_testnet_wallet_uses_the_faucet(monkeypatch):
    monkeypatch.setattr(xrpl_client, "generate_faucet_wallet", lambda client: WALLET)

    assert XrplClient(get_settings()).create_testnet_wallet() is WALLET


def test_faucet_failure_is_an_xrpl_error(monkeypatch):
    def fail(client):
        raise RuntimeError("faucet down")

    monkeypatch.setattr(xrpl_client, "generate_faucet_wallet", fail)

    with pytest.raises(XrplError, match="faucet down"):
        XrplClient(get_settings()).create_testnet_wallet()


def test_no_wallet_generation_on_mainnet(monkeypatch):
    monkeypatch.setenv("XRPL_NETWORK", "mainnet")
    get_settings.cache_clear()

    with pytest.raises(XrplError, match="only be generated on testnet"):
        XrplClient(get_settings()).create_testnet_wallet()
