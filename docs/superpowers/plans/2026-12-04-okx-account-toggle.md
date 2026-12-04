# Conto OKX reale (interruttore Paper / Reale) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Operare sul conto OKX reale di Leo dallo scanner con lo stesso ticket/grafico/pannelli del paper, attivato da un interruttore Paper / Reale.

**Architecture:** Un livello firmato (`backend/okx/private.py`) per REST e WebSocket privati OKX EEA; funzioni pure di mappatura (`backend/live/okx_map.py`); un `OkxAccount` (`backend/live/okx_account.py`) che tiene lo stato da WebSocket e risponde agli stessi comandi hub del paper con `account="okx_real"` e produce lo stesso snapshot. Frontend: un selettore unico del conto attivo, interruttore nella TopBar, conferma ordine, dialogo chiavi.

**Tech Stack:** Python 3 / FastAPI / httpx / websockets (già usati in `backend/okx/ws.py`), pytest; React + TypeScript + Vite.

**Spec:** `docs/superpowers/specs/2026-12-04-okx-account-toggle-design.md`

## Global Constraints

- Tutto il testo dell'interfaccia e dei messaggi d'errore in italiano.
- Host REST privato: `https://eea.okx.com`. WebSocket privato: provare `wss://wseea.okx.com:8443/ws/v5/private`, in alternativa `wss://ws.my.okx.com:8443/ws/v5/private` (costanti in `backend/config.py`; il primo che accetta il login si usa).
- Solo SWAP lineari, modalità posizione **net**, `tdMode` = `config["paper"]["margin_mode"]`, leva = `config["paper"]["leverage"]`.
- Nome conto: `okx_real`. Il replay resta sul conto `replay`.
- Chiavi in `data/okx_keys.json`, valori cifrati con Windows DPAPI; mai in log, in `config.public()` o in risposte hub.
- Tetto: `config["okx"]["max_order_usdt"]`, predefinito `10`, applicato nel backend agli ordini che aprono/aumentano.
- Ordini nuovi `okx_real` senza `confirmed=True` → rifiutati dal backend.
- Nessun test fa chiamate di rete. **Mai inviare ordini reali** durante sviluppo o verifica.
- Commit + push su `main` dopo ogni task (repo Rasama189/T-Scanner), messaggi in italiano come la cronologia.

## Review Focus

- Chiave senza permesso Trade → Reale solo in lettura: pulsanti d'ordine disattivati, nessun errore a ripetizione (test in Task 4).
- WebSocket caduto e riconnesso → lo stato viene riletto via REST, niente posizioni/ordini fantasma (test in Task 4).
- Quantità che dopo l'arrotondamento a `lotSz` scende sotto `minSz` o a zero → errore chiaro, nessun ordine (test in Task 3).
- Errore OKX in mezzo alla sostituzione SL/TP (nuovo piazzato, vecchio non annullato o viceversa) → mai una posizione senza stop: il vecchio si annulla solo se il nuovo è confermato (test in Task 4).
- Leva/margine non allineabili perché c'è già una posizione in altra modalità → ordine non inviato, errore OKX mostrato (test in Task 4).

---

### Task 1: Firma e client REST privato

**Files:**
- Create: `backend/okx/private.py`
- Modify: `backend/config.py` (costanti `OKX_PRIV_REST = "https://eea.okx.com"`, `OKX_WS_PRIVATE = ["wss://wseea.okx.com:8443/ws/v5/private", "wss://ws.my.okx.com:8443/ws/v5/private"]`; in `DEFAULTS` aggiungere `"okx": {"max_order_usdt": 10.0}`)
- Test: `backend/tests/test_okx_private.py`

**Interfaces:**
- Produces:
  - `sign(secret: str, ts: str, method: str, path: str, body: str = "") -> str` (base64 HMAC-SHA256 di `ts+METHOD+path+body`)
  - `iso_ts(now: float | None = None) -> str` (es. `2020-12-08T09:08:57.715Z`)
  - `auth_headers(creds: Creds, method: str, path: str, body: str, simulated: bool = False, now: float | None = None) -> dict`
  - `@dataclass Creds(key: str, secret: str, passphrase: str)` con `__repr__` che non mostra i valori
  - `class OkxApiError(Exception)` con attributi `code: str`, `msg: str`, `data: list`
  - `class PrivateRest(creds, base_url=OKX_PRIV_REST, simulated=False, transport=None)` con `async get(path, params=None) -> list`, `async post(path, body: dict | list) -> list`, `async close()`. `transport` è un `httpx.MockTransport` nei test.
  - `ws_login_args(creds, now=None) -> dict` (`{"apiKey", "passphrase", "timestamp" (secondi), "sign"}`, firma su `ts+"GET"+"/users/self/verify"`)

- [ ] **Step 1: Write the failing tests**

```python
def test_sign_known_vector():
    # vettore calcolato a mano: hmac sha256 base64
    assert sign("secret", "2020-12-08T09:08:57.715Z", "GET", "/api/v5/account/balance?ccy=BTC") == \
        base64.b64encode(hmac.new(b"secret", b"2020-12-08T09:08:57.715ZGET/api/v5/account/balance?ccy=BTC", hashlib.sha256).digest()).decode()

def test_iso_ts_format():
    assert iso_ts(1607418537.7151) == "2020-12-08T09:08:57.715Z"

def test_headers_real_have_no_simulated_flag():
    h = auth_headers(Creds("k", "s", "p"), "POST", "/api/v5/trade/order", '{"a":1}', now=0)
    assert h["OK-ACCESS-KEY"] == "k" and h["OK-ACCESS-PASSPHRASE"] == "p"
    assert "x-simulated-trading" not in h and h["Content-Type"] == "application/json"

def test_headers_simulated_flag():
    assert auth_headers(Creds("k", "s", "p"), "GET", "/x", "", simulated=True, now=0)["x-simulated-trading"] == "1"

def test_creds_repr_hides_secrets():
    assert "s3cr3t" not in repr(Creds("k", "s3cr3t", "pp"))

async def test_get_signs_query_and_uses_eea_host():  # MockTransport registra la richiesta
    # asserisce: url host == "eea.okx.com", header OK-ACCESS-SIGN == sign(secret, ts, "GET", "/api/v5/account/balance?ccy=USDT")

async def test_post_error_raises_okx_api_error():
    # risposta {"code":"1","msg":"","data":[{"sCode":"51008","sMsg":"Insufficient margin"}]} -> OkxApiError con code "51008"

def test_ws_login_args_signature():
    a = ws_login_args(Creds("k", "s", "p"), now=1700000000)
    assert a["timestamp"] == "1700000000" and a["sign"] == sign("s", "1700000000", "GET", "/users/self/verify")
```

- [ ] **Step 2: Run** `.venv\Scripts\python -m pytest backend/tests/test_okx_private.py -v` — Expected: FAIL (modulo mancante)
- [ ] **Step 3: Implement** `backend/okx/private.py`. Corpo JSON serializzato una sola volta (`json.dumps(body, separators=(",", ":"))`) e usato sia per la firma sia per l'invio. `OkxApiError`: se `code != "0"` usa il primo `sCode/sMsg` di `data` se presente. Rate limiter: riusare `RateLimiter` di `backend/okx/rest.py` (20 req/2 s). Mai includere header o corpo nei messaggi di log.
- [ ] **Step 4: Run** i test — Expected: PASS
- [ ] **Step 5: Commit + push** `git add backend/okx/private.py backend/config.py backend/tests/test_okx_private.py` — "Conto OKX: firma e client REST privato (host EEA), testati senza rete"

---

### Task 2: Chiavi cifrate (DPAPI)

**Files:**
- Create: `backend/okx/keys.py`
- Test: `backend/tests/test_okx_keys.py`

**Interfaces:**
- Produces:
  - `class KeyStore(path: Path = DATA_DIR / "okx_keys.json")` con `save(env: str, key: str, secret: str, passphrase: str) -> None`, `load(env: str) -> Creds | None`, `delete(env: str) -> None`, `has(env: str) -> bool`. `env` ∈ `{"real"}` (altri valori → `ValueError`).
  - `protect(data: bytes) -> bytes`, `unprotect(blob: bytes) -> bytes` (ctypes `crypt32.CryptProtectData/CryptUnprotectData`, base64 nel JSON).
  - istanza `keystore = KeyStore()`

- [ ] **Step 1: Write the failing tests** (`tmp_path`; segnati `skipif(sys.platform != "win32")`)

```python
def test_roundtrip(tmp_path):
    ks = KeyStore(tmp_path / "k.json"); ks.save("real", "AK", "SEC", "PASS")
    assert ks.load("real") == Creds("AK", "SEC", "PASS") and ks.has("real")

def test_file_has_no_plaintext(tmp_path):
    ks = KeyStore(tmp_path / "k.json"); ks.save("real", "AKVALUE", "SECVALUE", "PASSVALUE")
    raw = (tmp_path / "k.json").read_text()
    assert "AKVALUE" not in raw and "SECVALUE" not in raw and "PASSVALUE" not in raw

def test_delete(tmp_path): ...  # dopo delete: has False, load None

def test_unknown_env(tmp_path):
    with pytest.raises(ValueError): KeyStore(tmp_path / "k.json").save("demo", "a", "b", "c")

def test_empty_values_rejected(tmp_path):
    with pytest.raises(ValueError): KeyStore(tmp_path / "k.json").save("real", "", "b", "c")
```

- [ ] **Step 2: Run** — Expected: FAIL
- [ ] **Step 3: Implement** `backend/okx/keys.py`. Valori ripuliti con `.strip()`; scrittura atomica (file temporaneo + `replace`).
- [ ] **Step 4: Run** — Expected: PASS
- [ ] **Step 5: Commit + push** — "Conto OKX: chiavi salvate cifrate con Windows DPAPI in data/okx_keys.json"

---

### Task 3: Mappatura ordini e stato (funzioni pure)

**Files:**
- Create: `backend/live/__init__.py`, `backend/live/okx_map.py`
- Test: `backend/tests/test_okx_map.py`

**Interfaces:**
- Consumes: strumenti di `rest.instruments()` (`instId, ctVal, lotSz, minSz, tickSz`).
- Produces:
  - `to_contracts(qty: float, inst: dict) -> str` — arrotonda per difetto a `lotSz`, errore `ValueError("Quantità troppo piccola: minimo {min_base} {base}")` sotto `minSz`; restituisce stringa senza zeri superflui.
  - `to_base(sz: str | float, inst: dict) -> float`
  - `order_body(inst, side, type_, qty, px, reduce_only, sl, tp, td_mode, cl_ord_id) -> tuple[str, dict]` — restituisce `(path, body)`: `"/api/v5/trade/order"` per `market|limit`, `"/api/v5/trade/order-algo"` per `stop_market|stop_limit` (`ordType="trigger"`, `triggerPx`, `orderPx="-1"` o il limite, `triggerPxType="last"`). SL/TP → `attachAlgoOrds=[{"slTriggerPx", "slOrdPx": "-1", "tpTriggerPx", "tpOrdPx": "-1"}]` (solo le chiavi presenti). Prezzi formattati a `tickSz`.
  - `position_sltp_body(inst_id, td_mode, sl, tp) -> dict` — `ordType` `"oco"` se entrambi, altrimenti `"conditional"`; `closeFraction="1"`, `reduceOnly=True`, `side` opposto alla posizione (parametro `pos_side_dir: str` "long"|"short").
  - `parse_position(p: dict, inst: dict) -> dict` — campi snapshot paper: `inst, side ("long"/"short" dal segno di pos), qty (base), entry (avgPx), leverage, mode (mgnMode), margin (margin o imr), mark (markPx), upnl (upl), liq (liqPx o None), open_ts (cTime), fees (fee negata), funding (fundingFee negata), realized (realizedPnl), sl, tp (None qui; li riempie l'account)`.
  - `parse_order(o: dict, inst: dict) -> dict` — `id="o:"+ordId`, `type` (`market|limit`), `qty`, `px`, `trigger=None`, `reduce_only`, `ts`.
  - `parse_algo(a: dict, inst: dict) -> dict` — `id="a:"+algoId`; `trigger` → `type` `stop_market|stop_limit`; `conditional|oco` con `closeFraction="1"` → marcato `position_sltp=True` con `sl`/`tp`; gli altri (TP/SL parziali dall'app) → ordini normali con `type="stop_market"` e `trigger`.
  - `account_totals(bal: dict) -> dict` — da `account` (dettaglio USDT): `balance` (cashBal), `equity` (eq), `available` (availEq o availBal), `used_margin` (imr o frozenBal).
  - `ERRORI: dict[str, str]` — traduzioni dei codici noti: `51008` margine insufficiente, `51121` quantità non multipla del lotto, `51000` parametro errato, `50113`/`50111` chiave non valida, `50120`/`50121` permesso mancante (sola lettura), `59000` cambio modalità con posizioni aperte, `51004` leva oltre il limite.

- [ ] **Step 1: Write the failing tests** con strumento `BTC = {"instId": "BTC-USDT-SWAP", "base": "BTC", "ctVal": 0.01, "lotSz": 0.01, "minSz": 0.01, "tickSz": 0.1}`:

```python
def test_contracts_rounding(): assert to_contracts(0.0157, BTC) == "1.57" and to_contracts(0.01579, BTC) == "1.57"
def test_contracts_below_min():
    with pytest.raises(ValueError, match="troppo piccola"): to_contracts(0.00009, BTC)
def test_market_with_sltp():
    path, b = order_body(BTC, "buy", "market", 0.02, None, False, 90000.04, 110000.0, "isolated", "sc1")
    assert path == "/api/v5/trade/order" and b["sz"] == "2" and b["tdMode"] == "isolated" and "posSide" not in b
    assert b["attachAlgoOrds"] == [{"slTriggerPx": "90000", "slOrdPx": "-1", "tpTriggerPx": "110000", "tpOrdPx": "-1"}]
def test_limit_body(): ...      # ordType "limit", px a tickSz
def test_stop_limit_body(): ... # path order-algo, ordType trigger, triggerPx, orderPx = limite
def test_reduce_only_flag(): ...
def test_position_sltp_oco_and_single(): ...  # oco con entrambi, conditional con uno; side "sell" per long
def test_parse_position_short_and_base_qty(): ...  # pos "-3" -> side short, qty 0.03
def test_parse_algo_position_vs_partial(): ...    # closeFraction "1" -> position_sltp; sz parziale -> ordine normale
```

- [ ] **Step 2: Run** — FAIL · **Step 3: Implement** · **Step 4: Run** — PASS
- [ ] **Step 5: Commit + push** — "Conto OKX: conversione in contratti e mappatura ordini/posizioni, testate"

---

### Task 4: OkxAccount (stato, WebSocket privato, comandi)

**Files:**
- Create: `backend/live/okx_account.py`
- Test: `backend/tests/test_okx_account.py` (finto `PrivateRest` in memoria che registra le chiamate e risponde da dizionari; nessuna rete)

**Interfaces:**
- Consumes: Task 1 (`PrivateRest`, `OkxApiError`, `ws_login_args`, `Creds`), Task 2 (`keystore`), Task 3 (tutto), `market.instruments` per i dati strumento, `config`.
- Produces: `class OkxAccount(name="okx_real", rest_factory=PrivateRest)` con:
  - `async connect() -> dict` / `async disconnect()`; `status() -> dict` = `{"set", "connected", "can_trade", "error", "acct_ok", "pos_mode"}`
  - `async test() -> dict` (legge `/api/v5/account/config` e `/api/v5/account/balance`; `can_trade` da `perm` della config che contiene `"trade"`; `acct_ok` = `acctLv` ≠ `"1"`)
  - `async resync()` — rilegge `positions`, `orders-pending`, `orders-algo-pending` (`ordType=trigger`, `conditional`, `oco`), `balance`
  - `snapshot() -> dict` — stesso formato di `PaperAccount.snapshot()`, più `"can_trade"`; `day_pnl` = equity − equity all'inizio del giorno UTC (in memoria)
  - `async place(inst, side, type, qty, px=None, trigger=None, reduce_only=False, sl=None, tp=None, confirmed=False) -> dict`
  - `async cancel(order_id: str | None = None, inst: str | None = None) -> int`
  - `async modify(order_id: str, px=None, trigger=None)`
  - `async set_sltp(inst, sl=None, tp=None, clear_sl=False, clear_tp=False)`
  - `async position_action(inst, action)` con `breakeven|half|close|cancel_orders`
  - `async set_position_mode_net()` (solo senza posizioni/ordini)
  - callback `on_event(kind, data)` come il paper (`fill`, `closed`, `reject`)
  - istanza `okx_real = OkxAccount()`

Regole (dal design):
- `place`: se `not confirmed` → `ValueError("Conferma richiesta per un ordine sul conto reale")`; se `not can_trade` → `ValueError("Chiave in sola lettura: abilita il permesso Trade su OKX")`; se l'ordine apre/aumenta (non `reduce_only` e non nel verso opposto alla posizione per ≤ la sua quantità) e `qty × prezzo` (px, trigger o ultimo prezzo) > `max_order_usdt` → `ValueError(f"Ordine di {n:.2f} USDT oltre il tetto di {cap:.2f} USDT (Impostazioni)")`. Poi allinea leva (`/api/v5/account/set-leverage` `{instId, lever, mgnMode}`) se la cache differisce; se fallisce l'ordine non parte. `clOrdId` = `"sc"` + contatore (marca gli ordini dello scanner).
- Dopo un eseguito con SL/TP agganciati: piazza lo SL/TP di posizione (`position_sltp_body`) con i prezzi dell'ordine, **poi** annulla gli algo agganciati e gli SL/TP di posizione precedenti. Se il piazzamento fallisce, non annulla nulla e emette `reject` con l'errore.
- `set_sltp`/`breakeven`: amend (`/api/v5/trade/amend-algos`) dell'algo di posizione se esiste ed è dello stesso tipo, altrimenti nuovo + annulla i vecchi (sempre in quest'ordine). Validazione lato perdita/guadagno come `PaperAccount.set_sltp`, stessi messaggi.
- `cancel_orders` e `cancel(inst=...)`: tutti gli ordini e algo della coppia (anche quelli dall'app), con `cancel-batch-orders` e `cancel-algos`.
- `half`: mercato `reduceOnly` metà contratti arrotondata a `lotSz` (minimo `minSz`); `close`: `/api/v5/trade/close-position` `{instId, mgnMode}`.
- WebSocket: login con `ws_login_args`, iscrizione a `account`, `positions` (`instType=SWAP`), `orders` (`SWAP`), `orders-algo` (`SWAP`); ping `"ping"` ogni 20 s; a ogni (ri)connessione `resync()`; backoff 1→30 s; via `backend.supervise.forever`. Eventi `orders` con `state=filled|partially_filled` → `on_event("fill")`; posizione che sparisce → `on_event("closed", {inst, side, exit_px=avgPx dell'ultimo eseguito, pnl})`.
- Errori di permesso (`50120`, `50121`) → `can_trade=False`, nessun nuovo tentativo automatico.

- [ ] **Step 1: Write the failing tests** (finto REST):

```python
async def test_place_requires_confirmation(): ...          # confirmed=False -> ValueError "Conferma richiesta"
async def test_read_only_blocks_orders(): ...               # can_trade False -> ValueError "sola lettura", nessuna chiamata POST
async def test_cap_blocks_and_reduce_only_passes(): ...     # cap 10: 0.001 BTC a 100000 (100 USDT) bloccato; reduce_only uguale passa
async def test_leverage_synced_before_order(): ...          # prima chiamata set-leverage {lever:"3", mgnMode:"cross"}, poi trade/order
async def test_leverage_failure_stops_order(): ...          # set-leverage -> OkxApiError 59000: nessuna trade/order, errore tradotto
async def test_sltp_replace_never_unprotected(): ...        # ordine chiamate: order-algo nuovo PRIMA di cancel-algos vecchio
async def test_sltp_replace_failure_keeps_old(): ...        # order-algo nuovo fallisce -> nessuna cancel-algos
async def test_cancel_orders_cancels_foreign_too(): ...     # ordine con clOrdId estraneo incluso
async def test_half_rounds_to_lot(): ...                    # strumento lotSz 1, posizione 3 contratti -> mercato reduceOnly sz "1"
async def test_resync_after_reconnect_drops_ghosts(): ...   # stato con posizione X, resync senza X -> snapshot senza X
async def test_snapshot_shape_matches_paper(): ...          # stesse chiavi di PaperAccount.snapshot() + can_trade
async def test_permission_error_sets_read_only(): ...       # place -> 50120 -> can_trade False
```

- [ ] **Step 2: Run** — FAIL · **Step 3: Implement** · **Step 4: Run** — PASS
- [ ] **Step 5: Commit + push** — "Conto OKX: stato in tempo reale dal WebSocket privato e comandi d'ordine, con conferma, tetto e sola lettura"

---

### Task 5: Collegamento ai comandi hub e alle impostazioni

**Files:**
- Modify: `backend/main.py` (`cmd_order`, `cmd_cancel`, `cmd_modify`, `cmd_sltp`, `cmd_position_action`, `cmd_okx_link_status`, `cmd_settings`, `cmd_state`, avvio)
- Modify: `backend/config.py` (validazione `okx.max_order_usdt`: float ≥ 0)
- Test: `backend/tests/test_okx_hub.py`

**Interfaces:**
- Consumes: Task 2 `keystore`, Task 4 `okx_real`.
- Produces (comandi hub):
  - `order(..., confirmed: bool = False)`; `cancel(account, order_id: int | str | None, inst)`; `modify(account, order_id: int | str, ...)`: se `account == "okx_real"` → `okx_real`, altrimenti paper invariato. `ValueError`/`OkxApiError` → `ValueError` con testo italiano.
  - `okx_keys_set(key: str, secret: str, passphrase: str) -> dict` (salva, `connect()`, ritorna `status()`); `okx_keys_delete() -> dict`; `okx_link_status() -> dict` = `{"real": okx_real.status()}`; `okx_test() -> dict`; `okx_position_mode_net() -> dict`.
  - `state` include `paper["okx_real"]` se collegato. Push snapshot su canale `paper` con `name="okx_real"`.
  - All'avvio: se `keystore.has("real")` → `connect()` in background.

- [ ] **Step 1: Write the failing tests**

```python
def test_public_config_has_no_keys(): assert "okx_keys" not in json.dumps(config.public())
async def test_link_status_never_returns_secrets(): ...  # dopo okx_keys_set con finto account: nessun valore delle chiavi nel JSON
async def test_order_routes_to_okx(): ...                # account="okx_real" chiama okx_real.place con confirmed
async def test_paper_unchanged(): ...                    # account="live" non tocca okx_real
def test_max_order_validation(): ...                     # -5 -> ValueError
```

- [ ] **Step 2: Run** — FAIL · **Step 3: Implement** · **Step 4: Run** `.venv\Scripts\python -m pytest backend/tests -q` — PASS (tutta la suite)
- [ ] **Step 5: Commit + push** — "Conto OKX: comandi del ticket instradati al conto reale, comandi per chiavi e stato del collegamento"

---

### Task 6: Frontend — conto attivo, interruttore, indicatore del reale

**Files:**
- Modify: `frontend/src/lib/store.ts` (stato `trading: 'paper' | 'okx_real'`, iniziale `'paper'`, non salvato; `okxStatus`), `frontend/src/lib/types.ts` (`Account` + `can_trade?: boolean`; id ordine `number | string`)
- Create: `frontend/src/lib/account.ts` — `activeAccount(s: State): 'live' | 'replay' | 'okx_real'` (replay se attivo; altrimenti `okx_real` se `trading === 'okx_real'`; altrimenti `live`)
- Modify: `Chart.tsx` (righe ~121, 335, 739, 1245), `AccountPanel.tsx:16`, `Ticket.tsx`, `Dom.tsx`, `Positions.tsx` (tipi `account`, titolo "Posizioni OKX · REALE"), `TopBar.tsx` (interruttore Paper/Reale con `Seg`, Reale disattivato se `!okxStatus.real.connected`; saldo/P&L del conto attivo con etichetta "Saldo paper"/"Saldo OKX"), `App.tsx` (classe `acct-real` su `document.body` e barra `CONTO REALE · soldi veri`), `app.css` (bordo rosso 3px fisso `inset` attorno alla finestra, barra rossa, `.btn.buy/.sell` rossi pieni con etichetta "REALE" quando `body.acct-real`)
- Messaggi `link` per `paper` con `name="okx_real"` già gestiti dal reducer esistente (verificare).

- [ ] **Step 1:** Implementare; **Step 2:** `cd frontend && npx tsc --noEmit && npm run build` — nessun errore
- [ ] **Step 3: Commit + push** (incluso `frontend/dist`) — "Interruttore Paper / Reale nella barra in alto: ticket, grafico e pannelli sul conto scelto, bordo e barra rossi sul reale"

---

### Task 7: Frontend — chiavi, conferma ordine, sola lettura, tetto

**Files:**
- Modify: `frontend/src/components/Metrics.tsx` `LinkDialog` (campi attivi, `type="password"`, `autoComplete="off"`; Salva → `okx_keys_set`, poi campi svuotati; "Prova collegamento" → `okx_test`; "Elimina"; stato: chiave presente ✓, collegato, Trade sì/no, livello conto, modalità posizione con pulsante "Passa a net"; testo: "Crea la chiave con permessi Lettura + Trade, mai Prelievo, legata al tuo IP")
- Create: `frontend/src/components/ConfirmOrder.tsx` — `confirmRealOrder(o: {inst, side, type, qty, px?, trigger?, sl?, tp?}): Promise<boolean>` (dialogo modale: coppia, lato, tipo, quantità, prezzo/trigger, valore USDT, leva e margine dalle impostazioni, SL/TP; pulsanti "Annulla" e "Invia ordine REALE"; Esc = annulla)
- Modify: `Ticket.tsx`, `Dom.tsx`, `Chart.tsx` (ordine rapido ~1257): se `account === 'okx_real'` → `await confirmRealOrder(...)`; se `true` invia con `confirmed: true`, altrimenti niente
- Modify: stessi tre + `Positions.tsx`: se `acc.can_trade === false` → pulsanti disattivati con titolo "Chiave in sola lettura"
- Modify: `SettingsDrawer.tsx` — campo "Tetto per ordine sul conto reale (USDT)" → `settings({okx: {max_order_usdt}})`

- [ ] **Step 1:** Implementare; **Step 2:** `npx tsc --noEmit && npm run build` — nessun errore
- [ ] **Step 3: Commit + push** — "Conto OKX: dialogo chiavi attivo, conferma di ogni ordine reale, pulsanti disattivati con chiave in sola lettura, tetto nelle Impostazioni"

---

### Task 8: Riavvio e verifica nel browser (sola lettura)

- [ ] **Step 1:** Riavviare lo scanner con il metodo WMI distaccato (memoria `scanner-restart-detached`).
- [ ] **Step 2:** Nel browser integrato senza chiave: interruttore con Reale disattivato; Paper funziona come prima (ordine paper, linee, posizioni).
- [ ] **Step 3:** Chiedere a Leo di inserire **lui** la chiave reale **in sola lettura** nel dialogo. Claude non vede né digita le chiavi.
- [ ] **Step 4:** Verificare: stato "collegato, Trade: no"; passaggio a Reale → bordo e barra rossi; saldo, posizioni e ordini veri; pulsanti d'ordine disattivati con "Chiave in sola lettura". Nessun ordine inviato. Screenshot come prova.
- [ ] **Step 5:** Controllare che i log del programma non contengano `OK-ACCESS` né `passphrase`.
- [ ] **Step 6:** Commit + push finale; nota di consegna nella cartella condivisa delle sessioni.
