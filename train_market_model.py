"""Fit and evaluate a research model from Binance Spot monthly BTCUSDT 1h archives."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.strategy.indicators import enrich

FEATURES = ("rsi", "momentum_5", "volume_ratio", "atr_pct", "adx", "ema_slow_slope_5")
COLUMNS = ("open_time", "open", "high", "low", "close", "volume")
HOUR_MS = 3_600_000
HORIZON = 4
WARMUP = 200


def load_candles(archives: list[Path]) -> pd.DataFrame:
    if any(not path.name.startswith("BTCUSDT-1h-") or path.suffix.lower() != ".zip" for path in archives):
        raise ValueError("Expected BTCUSDT-1h monthly ZIP archives")
    candles = pd.concat(
        [pd.read_csv(path, header=None, usecols=range(len(COLUMNS)), names=COLUMNS) for path in archives],
        ignore_index=True,
    )
    # Binance Spot archives switched from milliseconds to microseconds in 2025.
    timestamps = candles.open_time.astype("int64")
    candles["open_time"] = timestamps.where(timestamps < 10**15, timestamps // 1000)
    candles = candles.sort_values("open_time", ignore_index=True)
    if candles.empty or not candles.open_time.diff().iloc[1:].eq(HOUR_MS).all():
        raise ValueError("Expected consecutive hourly candles without gaps or duplicates")
    prices = candles[["open", "high", "low", "close"]]
    if not np.isfinite(candles.to_numpy()).all() or (prices <= 0).any().any() or (candles.volume < 0).any():
        raise ValueError("Invalid OHLCV data")
    return candles


def fit(candles: pd.DataFrame) -> dict:
    indicators = enrich(candles)
    features = indicators[list(FEATURES)].to_numpy()
    # Observe the current close, enter at the next open, and exit at the open
    # four hours after entry. Purge training labels that overlap the holdout.
    target = (candles.open.shift(-HORIZON - 1) / candles.open.shift(-1) - 1).to_numpy()
    split = int(len(candles) * 0.8)
    train = slice(WARMUP, split - HORIZON - 1)
    holdout = slice(split, len(candles) - HORIZON - 1)
    x_train, y_train = features[train], target[train]
    x_test, y_test = features[holdout], target[holdout]
    if len(x_train) < 100 or len(x_test) < 50:
        raise ValueError("Provide enough candles for at least 100 training and 50 holdout rows")
    if not np.isfinite(np.concatenate((x_train, x_test))).all():
        raise ValueError("Selected candles produced non-finite indicators")

    mean = x_train.mean(axis=0)
    scale = x_train.std(axis=0)
    scale[scale == 0] = 1
    x_scaled = (x_train - mean) / scale
    intercept = float(y_train.mean())
    coefficients = np.linalg.solve(
        x_scaled.T @ x_scaled + 10 * np.eye(len(FEATURES)), x_scaled.T @ (y_train - intercept)
    )
    predictions = (x_test - mean) / scale @ coefficients + intercept
    return {
        "version": 1,
        "market": "BTCUSDT",
        "interval": "1h",
        "horizon_hours": HORIZON,
        "features": list(FEATURES),
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "coefficients": coefficients.tolist(),
        "intercept": intercept,
        "data_start_utc": pd.to_datetime(candles.open_time.iloc[0], unit="ms", utc=True).isoformat(),
        "data_end_utc": pd.to_datetime(candles.open_time.iloc[-1], unit="ms", utc=True).isoformat(),
        "training_rows": len(x_train),
        "holdout_rows": len(x_test),
        "holdout_start_utc": pd.to_datetime(candles.open_time.iloc[split], unit="ms", utc=True).isoformat(),
        "holdout_mae_bps": float(np.abs(predictions - y_test).mean() * 10_000),
        "zero_return_mae_bps": float(np.abs(y_test).mean() * 10_000),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, default=Path("data/btcusdt_1h_model.json"))
    args = parser.parse_args()
    model = fit(load_candles(args.archives))
    result = json.dumps(model, indent=2, allow_nan=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(result + "\n", encoding="utf-8")
    print(result)


if __name__ == "__main__":
    main()
