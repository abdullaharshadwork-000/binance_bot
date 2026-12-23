"""Local dashboard configuration for the next launch."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values, set_key
from pydantic import ValidationError

from app.config import Settings

RISK_FIELDS = {
    "risk_per_trade": "Risk per trade",
    "max_position_fraction": "Maximum allocation per position",
    "max_portfolio_exposure_fraction": "Maximum portfolio exposure",
    "max_daily_loss_fraction": "Daily loss limit",
    "stop_loss_pct": "Stop loss distance",
    "take_profit_pct": "Take profit distance",
    "min_signal_confidence": "Minimum entry confidence",
}
COUNT_FIELDS = {
    "max_concurrent_positions": "Maximum open positions",
    "universe_max_symbols": "Maximum discovered markets",
}
CREDENTIAL_FIELDS = ("binance_api_key", "binance_api_secret", "openai_api_key")
OPTION_FIELDS = ("mode", "allow_live_trading", "enable_llm_advisor", "enable_trailing_stop", "use_atr_stops")
EDITABLE_FIELDS = {*RISK_FIELDS, *COUNT_FIELDS, *OPTION_FIELDS, *CREDENTIAL_FIELDS, "confirm_live_orders"}
TOKEN = re.compile(r"[A-Za-z0-9._+/=-]{1,512}")


def _file_values(path: Path) -> dict:
    return {
        key.lower(): value for key, value in dotenv_values(path).items()
        if value is not None and key.lower() in Settings.model_fields
    }


def _input_limits(name: str) -> dict:
    limits = {}
    for item in Settings.model_fields[name].metadata:
        for name in ("ge", "gt", "le"):
            if hasattr(item, name):
                limits[name] = getattr(item, name)
    return limits


def read_dashboard_settings(active: Settings, path: Path) -> dict:
    saved = _file_values(path)

    def value(name):
        raw = saved.get(name, getattr(active, name))
        if name in OPTION_FIELDS and name != "mode":
            return str(raw).lower() in {"true", "1", "yes", "on", "y", "t"}
        return raw

    return {
        "active_mode": active.mode,
        "values": {name: value(name) for name in (*RISK_FIELDS, *COUNT_FIELDS, *OPTION_FIELDS)},
        "risk_fields": [{"name": name, "label": label, **_input_limits(name)} for name, label in RISK_FIELDS.items()],
        "count_fields": [{"name": name, "label": label, **_input_limits(name)} for name, label in COUNT_FIELDS.items()],
        "has_binance_keys": bool(value("binance_api_key") and value("binance_api_secret")),
        "has_openai_key": bool(value("openai_api_key")),
    }


def save_dashboard_settings(raw: bytes, active: Settings, path: Path) -> None:
    if len(raw) > 8192:
        raise ValueError("Settings request is too large.")
    try:
        updates = json.loads(raw)
    except (UnicodeError, ValueError) as exc:
        raise ValueError("Send a valid JSON settings object.") from exc
    if not isinstance(updates, dict) or not updates or updates.keys() - EDITABLE_FIELDS:
        raise ValueError("The form contains unsupported settings.")

    for name in RISK_FIELDS.keys() & updates.keys():
        if type(updates[name]) not in (int, float):
            raise ValueError(f"{RISK_FIELDS[name]} must be a number.")
    for name in COUNT_FIELDS.keys() & updates.keys():
        if type(updates[name]) is not int:
            raise ValueError(f"{COUNT_FIELDS[name]} must be a whole number.")
    for name in OPTION_FIELDS[1:]:
        if name in updates and type(updates[name]) is not bool:
            raise ValueError("Settings switches must be on or off.")
    for name in CREDENTIAL_FIELDS:
        if name in updates:
            token = updates[name]
            if token == "":
                del updates[name]
            elif not isinstance(token, str) or TOKEN.fullmatch(token) is None:
                raise ValueError("API keys must be pasted as a single token.")

    saved = _file_values(path)
    last_mode = saved.get("mode", active.mode)
    mode = updates.get("mode", last_mode)
    if mode not in ("paper", "testnet", "live"):
        raise ValueError("Select Paper, Testnet, or Live.")
    has_new_key = "binance_api_key" in updates
    has_new_secret = "binance_api_secret" in updates
    if has_new_key != has_new_secret or (mode in ("live", "testnet") and mode != last_mode and not has_new_key):
        raise ValueError("Enter the Binance key and secret together for the selected exchange mode.")
    if mode != "live":
        updates["allow_live_trading"] = False
    elif updates.get("allow_live_trading") is True and updates.get("confirm_live_orders") is not True:
        raise ValueError("Confirm that live orders can use real funds.")

    candidate = saved | updates
    candidate.pop("confirm_live_orders", None)
    updates.pop("confirm_live_orders", None)
    try:
        config = Settings(_env_file=None, **candidate)
    except ValidationError as exc:
        issue = exc.errors(include_input=False, include_context=False, include_url=False)[0]
        field = next(iter(issue["loc"]), None)
        label = RISK_FIELDS.get(field, COUNT_FIELDS.get(field, field))
        raise ValueError(f"{label}: {issue['msg']}" if label else issue["msg"]) from None
    if config.enable_llm_advisor and not config.openai_api_key:
        raise ValueError("Enter an OpenAI API key before enabling the advisor.")

    original = path.read_bytes() if path.exists() else b""
    existing_names = list(dotenv_values(path, interpolate=False))
    with NamedTemporaryFile(dir=path.parent, prefix=".env.", suffix=".tmp", delete=False) as temp:
        temp.write(original)
        temp_path = Path(temp.name)
    try:
        for name, value in updates.items():
            keys = [key for key in existing_names if key.lower() == name] or [name.upper()]
            formatted = str(value).lower() if isinstance(value, bool) else str(value)
            for key in keys:
                set_key(str(temp_path), key, formatted)
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
