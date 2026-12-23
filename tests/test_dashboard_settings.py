import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient


@pytest.fixture
def settings_client(tmp_path, monkeypatch):
    import app.main as main
    from app.config import Settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "settings", Settings(_env_file=None, mode="paper"))
    return TestClient(main.app), tmp_path / ".env"


def test_save_settings_persists_next_launch_without_exposing_keys(settings_client):
    client, path = settings_client
    path.write_text("# Preserve this comment\nmode=paper\nCYCLE_SECONDS=15\n", encoding="utf-8")
    submitted = {
        "mode": "testnet", "risk_per_trade": 0.005, "max_concurrent_positions": 3,
        "binance_api_key": "fake-key", "binance_api_secret": "fake-secret",
        "openai_api_key": "fake-openai", "enable_llm_advisor": True,
    }
    saved = client.post("/bot/settings", json=submitted)
    assert saved.json() == {"restart_required": True}
    draft = client.get("/bot/settings")
    assert draft.headers["Cache-Control"] == "no-store"
    assert draft.json()["values"]["mode"] == "testnet"
    assert draft.json()["active_mode"] == "paper"
    assert draft.json()["has_binance_keys"] and draft.json()["has_openai_key"]
    assert all(value not in draft.text + saved.text for value in ("fake-key", "fake-secret", "fake-openai"))
    values = dotenv_values(path)
    assert values["mode"] == "testnet"
    assert values["BINANCE_API_SECRET"] == "fake-secret"
    assert values["CYCLE_SECONDS"] == "15"
    assert "# Preserve this comment" in path.read_text(encoding="utf-8")
    assert client.post("/bot/settings", json={"mode": "testnet", "risk_per_trade": 0.004}).status_code == 200
    assert dotenv_values(path)["BINANCE_API_SECRET"] == "fake-secret"


@pytest.mark.parametrize(
    ("patch", "reason"),
    [
        ({"mode": "testnet"}, "Binance key and secret"),
        ({"mode": "live", "allow_live_trading": True, "binance_api_key": "a", "binance_api_secret": "b"}, "Confirm"),
        (
            {"mode": "live", "allow_live_trading": True, "confirm_live_orders": True,
             "binance_api_key": "a", "binance_api_secret": "b"},
            "LIVE_PROTECTION_VALIDATED",
        ),
        ({"risk_per_trade": 0.5}, "Risk per trade"),
        ({"openai_api_key": "bad\nsecret"}, "single token"),
        ({"live_protection_validated": True}, "unsupported settings"),
    ],
)
def test_invalid_settings_leave_dotenv_unchanged(settings_client, patch, reason):
    client, path = settings_client
    path.write_text("MODE=paper\n", encoding="utf-8")
    before = path.read_bytes()
    rejected = client.post("/bot/settings", json=patch)
    assert rejected.status_code == 422
    assert reason in rejected.json()["detail"]
    assert "bad\nsecret" not in rejected.text
    assert path.read_bytes() == before


def test_settings_reject_cross_origin_reads_and_writes(settings_client):
    client, path = settings_client
    headers = {"Origin": "https://other.example"}
    assert client.get("/bot/settings", headers=headers).status_code == 403
    assert client.post("/bot/settings", json={"mode": "paper"}, headers=headers).status_code == 403
    assert not path.exists()


def test_validated_live_settings_can_be_saved_without_starting_the_engine(settings_client):
    client, path = settings_client
    path.write_text("MODE=paper\nLIVE_PROTECTION_VALIDATED=true\n", encoding="utf-8")
    response = client.post("/bot/settings", json={
        "mode": "live", "allow_live_trading": True, "confirm_live_orders": True,
        "binance_api_key": "fake-key", "binance_api_secret": "fake-secret",
    })
    assert response.status_code == 200
    assert client.get("/health").json()["mode"] == "paper"
    assert dotenv_values(path)["ALLOW_LIVE_TRADING"] == "true"
    assert "CONFIRM_LIVE_ORDERS" not in dotenv_values(path)
    assert client.post("/bot/settings", json={"mode": "paper"}).status_code == 200
    assert dotenv_values(path)["ALLOW_LIVE_TRADING"] == "false"
