# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Fixed by SPEC.md: Python 3.11+ backend (FastAPI, uvicorn, httpx, websockets, numpy, SQLite) serving a React + Vite + TypeScript dashboard on http://localhost:8000. Chart: TradingView Lightweight Charts plus custom canvas layers for order flow.

## Users

One trader (Leo), Italian, running the program on his own Windows laptop (~1366–1536 px wide). He watches the scanner during trading sessions, opens candidates on the chart, reads the news, and decides by hand whether to enter on the exchange. He practices execution in paper trading.

## Product Purpose

Scan every OKX perpetual quoted in USDT and USDC on closed 3-minute candles and flag EMA9 / session-VWAP crosses confirmed by the close, then follow the positions he marks "Entrato" until the exit rule fires. Success: signals within 10 s of candle close, values matching TradingView within 0.05%, a stable 24 h run.

## Positioning

A personal tool, not a product for sale: one strategy, executed exactly and fast, with the order-flow context (footprint, delta/CVD, profiles, liquidity heatmap, DOM, tape) and a paper account in the same screen. No real orders ever reach the exchange.

## Operating Context

- Long sessions with the dashboard open next to the exchange; notifications and sound pull attention back on new signals and exits.
- Data from OKX public API v5 (REST + WebSocket) and news from CryptoPanic (free token, "Powered by CryptoPanic") with Google News RSS fallback.
- Leo is an OKX Europe user (X-Perps, max 10x leverage); the scanner still covers all global perpetuals (confirmed 2026-12-01).

## Capabilities and Constraints

- UI language: Italian. Dark theme (specified).
- Three zones: signals left, chart centre, account/positions right; side columns must collapse on a laptop screen.
- Trades and book only for the instrument open in the chart; order-flow history exists only from when the program recorded it.
- Out of scope for v1: equities, AI news summaries, real orders, signal filters (an empty filter panel is reserved).
- Open: real OKX fee tier, VWAP volume unit (contracts vs base currency) to confirm against TradingView, CryptoPanic token not yet created.

## Brand Commitments

None beyond the spec: Italian copy, dark theme, order-flow tools named in our own words ("inspired by, not a copy of" DeepCharts).

## Evidence on Hand

SPEC.md (from the Claude Docs spec). No logos or brand assets. Do not invent performance figures or backtest results.

## Product Principles

1. Exactness over decoration: every number must match its source and be readable at a glance.
2. The signal is the moment: a new signal or an exit must be impossible to miss, everything else stays quiet.
3. Never ambiguous about money: paper vs replay vs live price, long vs short, realised vs unrealised are always explicit.
4. Survive the day: reconnects, restarts and missing candles are handled without the user noticing.
