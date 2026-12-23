from app.storage.db import TradingDB
from app.ui.dashboard import DASHBOARD_HTML


def test_dashboard_has_plain_language_sections():
    assert "Focused Market Decision" in DASHBOARD_HTML
    assert "Focused Market Risk" in DASHBOARD_HTML
    assert "Recent Portfolio Trades" in DASHBOARD_HTML
    assert "What the Dashboard Means" in DASHBOARD_HTML
    assert "Market watchlist" in DASHBOARD_HTML
    assert 'href="#watchlist"' in DASHBOARD_HTML
    assert "Start trading" in DASHBOARD_HTML
    assert "Discover top markets" in DASHBOARD_HTML
    assert "Search symbol" in DASHBOARD_HTML
    assert "Focus market" in DASHBOARD_HTML
    assert "Recent Portfolio Trades" in DASHBOARD_HTML
    assert "Portfolio Performance Summary" in DASHBOARD_HTML


def test_dashboard_notices_are_compact_nonblocking_and_debounced():
    assert 'id="liveNotice" class="notice" role="status" aria-live="polite" hidden' in DASHBOARD_HTML
    assert ".notice{position:fixed" in DASHBOARD_HTML
    assert "max-height:min(28vh,200px)" in DASHBOARD_HTML
    assert "function setLiveNotice(message)" in DASHBOARD_HTML
    assert "noticeClearTimer=setTimeout" in DASHBOARD_HTML
    assert "New entries blocked: '+entryBlock" in DASHBOARD_HTML
    assert "$('liveNotice').style.display" not in DASHBOARD_HTML


def test_performance_summary_is_scoped_by_mode_and_symbol(tmp_path):
    db = TradingDB(str(tmp_path / "bot.db"))
    db.init()

    first = db.open_trade(
        mode="paper",
        symbol="BTCUSDT",
        quantity=1,
        entry_price=100,
        entry_fee=0,
        reason="test",
        stop_price=95,
        take_profit_price=110,
    )
    db.close_trade(first, 110, 0, "take profit")

    second = db.open_trade(
        mode="paper",
        symbol="BTCUSDT",
        quantity=1,
        entry_price=100,
        entry_fee=0,
        reason="test",
        stop_price=95,
        take_profit_price=110,
    )
    db.close_trade(second, 95, 0, "stop loss")

    live = db.open_trade(
        mode="live",
        symbol="BTCUSDT",
        quantity=1,
        entry_price=100,
        entry_fee=0,
        reason="different mode",
        stop_price=95,
        take_profit_price=110,
    )

    summary = db.performance_summary(mode="paper", symbol="BTCUSDT")
    assert summary["closed_trades"] == 2
    assert summary["wins"] == 1
    assert summary["losses"] == 1
    assert summary["win_rate"] == 0.5
    assert summary["total_pnl"] == 5
    assert len(summary["equity_curve"]) == 2
    assert db.get_open_trade("BTCUSDT", "paper") is None
    assert db.get_open_trade("BTCUSDT", "live")["id"] == live



def test_portfolio_performance_summary_combines_configured_symbols(tmp_path):
    db = TradingDB(str(tmp_path / "bot.db"))
    db.init()

    btc = db.open_trade(
        mode="testnet",
        symbol="BTCUSDT",
        quantity=1,
        entry_price=100,
        entry_fee=0,
        reason="btc",
        stop_price=95,
        take_profit_price=110,
    )
    db.close_trade(btc, 110, 0, "btc win")

    sol = db.open_trade(
        mode="testnet",
        symbol="SOLUSDT",
        quantity=1,
        entry_price=100,
        entry_fee=0,
        reason="sol",
        stop_price=95,
        take_profit_price=110,
    )
    db.close_trade(sol, 90, 0, "sol loss")

    ignored = db.open_trade(
        mode="testnet",
        symbol="XRPUSDT",
        quantity=1,
        entry_price=100,
        entry_fee=0,
        reason="ignored",
        stop_price=95,
        take_profit_price=110,
    )
    db.close_trade(ignored, 150, 0, "not configured")

    summary = db.performance_summary_portfolio(
        mode="testnet",
        symbols=["BTCUSDT", "SOLUSDT"],
    )

    assert summary["closed_trades"] == 2
    assert summary["wins"] == 1
    assert summary["losses"] == 1
    assert summary["total_pnl"] == 0
    assert len(summary["equity_curve"]) == 2
    assert {point["symbol"] for point in summary["equity_curve"]} == {
        "BTCUSDT",
        "SOLUSDT",
    }

def test_partial_close_keeps_remaining_position(tmp_path):
    db = TradingDB(str(tmp_path / "bot.db"))
    db.init()
    trade_id = db.open_trade(
        mode="paper",
        symbol="BTCUSDT",
        quantity=2,
        entry_price=100,
        entry_fee=2,
        reason="test",
        stop_price=95,
        take_profit_price=110,
    )

    closed = db.close_trade(
        trade_id,
        110,
        0.5,
        "partial",
        executed_quantity=0.5,
    )

    assert closed["partial"] is True
    assert closed["remaining_quantity"] == 1.5
    open_trade = db.get_open_trade("BTCUSDT", "paper")
    assert open_trade is not None
    assert open_trade["quantity"] == 1.5


def test_fast_market_monitor_defaults():
    from app.config import Settings

    settings = Settings(_env_file=None)
    assert settings.cycle_seconds == 1.0
    assert settings.use_websocket_market_data is True
    assert settings.market_data_stale_seconds >= settings.cycle_seconds


def test_interval_refresh_math():
    from app.agents.orchestrator import interval_to_ms

    assert interval_to_ms("1m") == 60_000
    assert interval_to_ms("15m") == 900_000
    assert interval_to_ms("1h") == 3_600_000


def test_dashboard_analysis_button_is_read_only_and_frontend_marks_stale_data():
    assert "act('/bot/analyze'" in DASHBOARD_HTML
    assert "Analyze market" in DASHBOARD_HTML
    assert "Scan all markets" in DASHBOARD_HTML
    assert "refreshUniverse" in DASHBOARD_HTML
    assert "onclick=\"act('/bot/run-once'" not in DASHBOARD_HTML
    assert "dashboard-stale" in DASHBOARD_HTML
    assert "Focused Market Order" in DASHBOARD_HTML
    assert "Faded = forming candle" in DASHBOARD_HTML


def test_dashboard_exposes_full_supported_interval_choices():
    from app.config import SUPPORTED_INTERVALS

    for interval in SUPPORTED_INTERVALS:
        assert f'value="{interval}"' in DASHBOARD_HTML


def test_dashboard_formats_execution_details_as_rows_instead_of_raw_json():
    assert "JSON.stringify(e.details)" not in DASHBOARD_HTML
    assert "Trade ID" in DASHBOARD_HTML
    assert "Client order ID" in DASHBOARD_HTML
    assert "Executed quantity" in DASHBOARD_HTML
    assert "Position quantity" in DASHBOARD_HTML
    assert "Fill price" in DASHBOARD_HTML
    assert "Protection status" in DASHBOARD_HTML
    assert "Fee basis" in DASHBOARD_HTML
    assert "CONFIGURED-RATE ESTIMATE" in DASHBOARD_HTML
    assert "Commission · ${esc(c.asset)}" in DASHBOARD_HTML


def test_candlestick_chart_has_zoom_pan_and_fit_controls():
    assert 'id="chartZoomIn"' in DASHBOARD_HTML
    assert 'id="chartZoomOut"' in DASHBOARD_HTML
    assert 'id="chartBack"' in DASHBOARD_HTML
    assert 'id="chartForward"' in DASHBOARD_HTML
    assert 'id="chartLatest"' in DASHBOARD_HTML
    assert 'id="chartAll"' in DASHBOARD_HTML
    assert 'id="chartWindow"' in DASHBOARD_HTML
    assert "function candleViewport()" in DASHBOARD_HTML
    assert "function setChartViewCount(" in DASHBOARD_HTML
    assert "function panChart(" in DASHBOARD_HTML
    assert "addEventListener('wheel'" in DASHBOARD_HTML
    assert "addEventListener('pointerdown'" in DASHBOARD_HTML


def test_candlestick_chart_supports_300_loaded_candles_and_readable_bodies():
    assert '<option value="300">300</option>' in DASHBOARD_HTML
    assert "Math.max(3,Math.min(18,step*.72))" in DASHBOARD_HTML


def test_candlestick_autoscale_does_not_include_distant_stop_take_levels():
    assert "const scaleValues=[" in DASHBOARD_HTML
    assert "Number(pos.stop_price)" not in DASHBOARD_HTML.split("const scaleValues=[",1)[1].split("].filter(Number.isFinite);",1)[0]
    assert "Number(pos.take_profit_price)" not in DASHBOARD_HTML.split("const scaleValues=[",1)[1].split("].filter(Number.isFinite);",1)[0]
    assert "function drawTradeLevel(" in DASHBOARD_HTML
    assert "TAKE" in DASHBOARD_HTML
    assert "STOP" in DASHBOARD_HTML
    assert "above?'↑':'↓'" in DASHBOARD_HTML
