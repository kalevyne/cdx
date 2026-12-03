from app.schemas.setup import (
    BoxAppCheck,
    BoxConnectionCheck,
    DashboardRootCheck,
    DatabaseCheck,
    FolderLayoutCheck,
    SetupStatus,
    XrplCheck,
)
from scripts.doctor import format_status, init_env


def _example(tmp_path):
    example = tmp_path / ".env.example"
    example.write_text("BOX_CLIENT_ID=\nBOX_CLIENT_SECRET=secret\nSESSION_SECRET=\nOTHER=1\n")
    return example


def test_init_creates_env_with_a_session_secret(tmp_path):
    env = tmp_path / ".env"

    blank = init_env(env, _example(tmp_path))

    text = env.read_text()
    assert "SESSION_SECRET=\n" not in text
    assert len(text.split("SESSION_SECRET=")[1].splitlines()[0]) >= 32
    assert blank == ["BOX_CLIENT_ID"]


def test_init_keeps_an_existing_env(tmp_path):
    env = tmp_path / ".env"
    env.write_text("BOX_CLIENT_ID=id\nBOX_CLIENT_SECRET=s\nSESSION_SECRET=keep-me\n")

    assert init_env(env, _example(tmp_path)) == []
    assert "SESSION_SECRET=keep-me" in env.read_text()


def test_format_status_marks_each_check():
    status = SetupStatus(
        ready=False,
        box_app=BoxAppCheck(state="ok", detail="set", redirect_uris=["https://a/cb"]),
        box_connection=BoxConnectionCheck(state="missing", detail="connect Box"),
        dashboard_root=DashboardRootCheck(state="missing", detail="choose"),
        folder_layout=FolderLayoutCheck(state="missing", detail="later"),
        xrpl=XrplCheck(state="error", detail="unfunded", network="testnet"),
        database=DatabaseCheck(state="ok", detail="SQLite", dialect="sqlite"),
    )

    text = format_status(status)

    assert "✓ Box app keys: set" in text
    assert "• Box connection: connect Box" in text
    assert "✗ XRPL wallet (testnet): unfunded" in text
    assert "https://a/cb" in text


def test_init_with_the_real_example_only_fills_the_secret(tmp_path):
    from pathlib import Path

    example = Path(__file__).resolve().parent.parent / ".env.example"
    env = tmp_path / ".env"

    blank = init_env(env, example)

    original, written = example.read_text().splitlines(), env.read_text().splitlines()
    changed = [(a, b) for a, b in zip(original, written, strict=True) if a != b]
    assert [a for a, _ in changed] == ["SESSION_SECRET="]
    assert blank == ["BOX_CLIENT_ID", "BOX_CLIENT_SECRET"]
