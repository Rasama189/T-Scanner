"""Cosa guarda il giudice. Un solo calcolo per lo storico e per il vivo.

Ogni valore usa solo candele con `close_ts <= t`. Le distanze sono in ATR della candela di riferimento, così asset diversi
si confrontano. Le grandezze con una direzione sono "a favore": positive se spingono dalla parte del trade.
"""
from __future__ import annotations

import math

import polars as pl

from backend.backtest.strategies import session_open, session_profile

H1, DAY = 3_600_000, 86_400_000
STORIA_GIORNI = 400  # dal vivo bastano queste giornate di candele per avere gli stessi valori dello storico
GIORNI_PROFILO = 5

# moltiplicate per il lato
CON_SEGNO = {
    "corpo": "corpo della candela, a favore",
    "chiusura_nel_range": "dove ha chiuso la candela fra minimo e massimo, a favore",
    "mov_1": "movimento dell'ultima candela", "mov_6": "movimento delle ultime 6 candele",
    "mov_12": "movimento delle ultime 12 candele", "mov_48": "movimento delle ultime 48 candele",
    "rsi14": "RSI a 14 rispetto a 50", "rsi3": "RSI a 3 rispetto a 50",
    "distanza_ema9": "distanza dalla EMA 9", "distanza_ema21": "distanza dalla EMA 21", "distanza_ema55": "distanza dalla EMA 55",
    "distanza_media200": "distanza dalla media a 200 candele", "pendenza_ema55": "pendenza della EMA 55",
    "distanza_vwap": "distanza dal VWAP di giornata", "distanza_poc": "distanza dal prezzo più scambiato degli ultimi 5 giorni",
    "canale_veloce": "posizione rispetto al canale veloce (medie di massimi e minimi, 17 ore, come 30 minuti/34)",
    "canale_lento": "posizione rispetto al canale lento (medie di massimi e minimi, 1 ora/89)",
    "canali_distanza": "distanza fra le linee dei massimi dei due canali",
    "canali_variazione": "quanto si è allargata quella distanza in 6 ore",
    "mov_7g": "movimento degli ultimi 7 giorni", "mov_30g": "movimento degli ultimi 30 giorni",
    "distanza_ema50_1g": "distanza dalla EMA 50 giornaliera",
    "funding_24h": "funding delle ultime 24 ore (punti base), positivo se lo paga questo lato",
    "funding_3g": "funding medio al giorno degli ultimi 3 giorni (punti base), positivo se lo paga questo lato",
    "mercato_4h": "movimento di BTC (o SPY) in 4 ore", "mercato_24h": "movimento di BTC (o SPY) in un giorno",
    "mercato_trend": "distanza di BTC (o SPY) dalla media a 200 ore",
    "mercato_ampiezza": "quota di asset in salita nell'ultimo giorno, rispetto a metà",
    "forza_relativa": "movimento di un giorno in più rispetto a BTC (o SPY)",
}
# (nome per il long, nome per lo short): il lato scambia le due
COPPIE = [("ombra_contro", "ombra_favore"), ("spazio_avanti_20", "spazio_dietro_20"), ("spazio_avanti_100", "spazio_dietro_100"),
          ("va_avanti", "va_dietro")]
_COPPIE_TESTO = {
    "ombra_contro": "ombra della candela dalla parte del trade: respinta contraria", "ombra_favore": "ombra dalla parte opposta: respinta a favore",
    "spazio_avanti_20": "spazio fino all'estremo delle ultime 20 candele nella direzione del trade",
    "spazio_dietro_20": "distanza dall'estremo opposto delle ultime 20 candele",
    "spazio_avanti_100": "come sopra, su 100 candele, davanti", "spazio_dietro_100": "come sopra, su 100 candele, dietro",
    "va_avanti": "spazio fino al bordo della zona più scambiata davanti", "va_dietro": "distanza dal bordo della zona più scambiata dietro",
}
_SENZA_SEGNO = {
    "ampiezza_candela": "ampiezza della candela in ATR", "atr_pct": "ATR in percentuale del prezzo",
    "volatilita_regime": "ATR rispetto alla sua media di 100 candele",
    "volatilita_breve_lunga": "volatilità delle ultime 12 candele rispetto alle ultime 96",
    "volume_relativo": "volume rispetto alle 20 candele precedenti",
    "volume_stessa_ora": "volume rispetto alla stessa ora dei 10 giorni precedenti",
    "mercato_volatilita": "volatilità di BTC (o SPY) rispetto al suo solito", "correlazione": "quanto si muove insieme a BTC (o SPY), 168 ore",
    "ora_sin": "ora del giorno", "ora_cos": "ora del giorno", "giorno_sin": "giorno della settimana", "giorno_cos": "giorno della settimana",
    "borsa_usa": "borsa di New York aperta", "rango": "posto fra le crypto più scambiate del mese", "lato": "long o short",
    "fonte": "quale segnale ha proposto il trade", "rif": "candela di riferimento", "classe": "tipo di asset",
}
_STATO = {
    "r_ora": "guadagno attuale in R", "mfe_r": "miglior guadagno raggiunto in R", "mae_r": "peggior momento in R",
    "ore_aperto": "ore dall'ingresso", "ore_senza_record": "ore dall'ultimo miglior prezzo",
}
INGRESSO = [*CON_SEGNO, *(n for p in COPPIE for n in p), *_SENZA_SEGNO]
TENUTA = [*INGRESSO, *_STATO]
DESCRIZIONI = CON_SEGNO | _COPPIE_TESTO | _SENZA_SEGNO | _STATO


def _ricorsiva(x: pl.Series, n: int, alpha: float) -> pl.Series:
    """Media esponenziale che parte dalla media semplice dei primi n valori, come TradingView e lo scanner."""
    if len(x) < n:
        return pl.Series([None] * len(x), dtype=pl.Float64)
    y = pl.concat([pl.Series([None] * (n - 1), dtype=pl.Float64), pl.Series([sum(x[:n].to_list()) / n], dtype=pl.Float64),
                   x[n:].cast(pl.Float64)])
    return y.ewm_mean(alpha=alpha, adjust=False)


def ema(x: pl.Series, n: int) -> pl.Series:
    return _ricorsiva(x, n, 2 / (n + 1))


def atr(d: pl.DataFrame, n: int = 14) -> pl.Series:
    p = pl.col("c").shift()
    tr = d.select(pl.max_horizontal(pl.col("h") - pl.col("l"), (pl.col("h") - p).abs(), (pl.col("l") - p).abs())).to_series()
    return _ricorsiva(tr, n, 1 / n)


def rsi(c: pl.Series, n: int) -> pl.Series:
    if len(c) < 2:
        return pl.Series([None] * len(c), dtype=pl.Float64)
    d, vuoto = c.diff()[1:], pl.Series([None], dtype=pl.Float64)
    su, giu = (pl.concat([vuoto, _ricorsiva(x, n, 1 / n)]) for x in (d.clip(lower_bound=0), (-d).clip(lower_bound=0)))
    s = su + giu
    return pl.select(pl.when(s > 0).then(100 * su / s).when(s == 0).then(50.0)).to_series()


def tavola(d: pl.DataFrame) -> pl.DataFrame:
    """Valori della candela di riferimento, non ancora orientati secondo il lato."""
    d = d.with_columns(atr=atr(d), rsi14=rsi(d["c"], 14), rsi3=rsi(d["c"], 3), **{f"ema{n}": ema(d["c"], n) for n in (9, 21, 55)})
    c, a, r = pl.col("c"), pl.col("atr"), pl.col("h") - pl.col("l")
    rng = pl.when(r > 0).then(r)
    rend = c / c.shift() - 1
    stessa_ora = pl.col("vol").shift().rolling_mean(10, min_samples=5).over(pl.col("ts") % DAY)
    media20 = pl.col("vol").shift().rolling_mean(20)
    pos = lambda e: pl.when(e > 0).then(e)
    d = d.with_columns(
        corpo=(c - pl.col("o")) / a, chiusura_nel_range=((c - pl.col("l")) / rng * 2 - 1).fill_null(0.0),
        **{f"mov_{k}": (c - c.shift(k)) / (a * math.sqrt(k)) for k in (1, 6, 12, 48)},
        rsi14=(pl.col("rsi14") - 50) / 50, rsi3=(pl.col("rsi3") - 50) / 50,
        **{f"distanza_ema{n}": (c - pl.col(f"ema{n}")) / a for n in (9, 21, 55)},
        distanza_media200=(c - c.rolling_mean(200)) / a, pendenza_ema55=(pl.col("ema55") - pl.col("ema55").shift(5)) / a,
        ombra_alta=((pl.col("h") - pl.max_horizontal("o", "c")) / rng).fill_null(0.0),
        ombra_bassa=((pl.min_horizontal("o", "c") - pl.col("l")) / rng).fill_null(0.0),
        **{f"sopra_{n}": (pl.col("h").rolling_max(n) - c) / a for n in (20, 100)},
        **{f"sotto_{n}": (c - pl.col("l").rolling_min(n)) / a for n in (20, 100)},
        ampiezza_candela=r / a, atr_pct=a / c * 100, volatilita_regime=a / a.rolling_mean(100),
        volatilita_breve_lunga=rend.rolling_std(12) / pos(rend.rolling_std(96)),
        volume_relativo=pl.col("vol") / pos(media20), volume_stessa_ora=pl.col("vol") / pos(stessa_ora))
    return d


def profilo(h1: pl.DataFrame, dal: int | None = None) -> pl.DataFrame:
    """POC, VAH e VAL delle ultime 5 giornate con scambi, noti da mezzanotte. Stesso calcolo dello scanner, su candele 1h.
    `dal`: calcola solo quelli che servono da quell'istante in poi."""
    d = h1.select("ts", "o", "h", "l", "c", "vol", g=pl.col("ts") // DAY * DAY)
    if dal is not None and d.height:  # l'ultimo profilo già noto in quell'istante e i successivi
        g = d["g"].unique().sort()
        d = d.filter(pl.col("g") >= g[max(0, g.filter(g + DAY <= dal).len() - GIORNI_PROFILO)])
    giorni = [(k, x.drop("g").rows()) for (k,), x in d.partition_by("g", as_dict=True, maintain_order=True).items()]
    out = []
    for i in range(GIORNI_PROFILO - 1, len(giorni)):
        p = session_profile([r for _, x in giorni[i - GIORNI_PROFILO + 1:i + 1] for r in x], 70)
        if p:
            out.append((giorni[i][0] + DAY, *p))
    return pl.DataFrame(out, schema={"close_ts": pl.Int64, "poc": pl.Float64, "vah": pl.Float64, "val": pl.Float64}, orient="row")


def _tavola_ore(h1: pl.DataFrame, giorno: int) -> pl.DataFrame:
    """VWAP di giornata, canali di Leo e movimento di un giorno, sempre sulle candele da 1 ora."""
    src, d = pl.col("o", "h", "l", "c"), pl.col("ts") // DAY
    pv = pl.sum_horizontal(src) / 4 * pl.col("vol")
    x = h1.with_columns(atr1=atr(h1), _pv=pv.cum_sum().over(d), _v=pl.col("vol").cum_sum().over(d))
    hi, lo = pl.col("h"), pl.col("l")
    dist = hi.rolling_mean(17) - hi.rolling_mean(89)
    return x.select("close_ts", c1="c", vwap=pl.when(pl.col("_v") > 0).then(pl.col("_pv") / pl.col("_v")).otherwise("c"),
                    veloce=(hi.rolling_mean(17) + lo.rolling_mean(17)) / 2, lento=(hi.rolling_mean(89) + lo.rolling_mean(89)) / 2,
                    canali=dist, canali_var=dist - dist.shift(6),
                    giorno1=(pl.col("c") - pl.col("c").shift(giorno)) / (pl.col("atr1") * math.sqrt(giorno)),
                    rend1=pl.col("c") / pl.col("c").shift() - 1)


def _tavola_giorni(d1: pl.DataFrame) -> pl.DataFrame:
    x = d1.with_columns(a=atr(d1), e=ema(d1["c"], 50))
    c, a = pl.col("c"), pl.col("a")
    return x.select("close_ts", mov_7g=(c - c.shift(7)) / (a * math.sqrt(7)), mov_30g=(c - c.shift(30)) / (a * math.sqrt(30)),
                    distanza_ema50_1g=(c - pl.col("e")) / a)


def ore_al_giorno(classe: str) -> int:
    """Quante candele da 1 ora fanno un giorno della guida: BTC sempre aperto, SPY una seduta."""
    return 24 if classe == "crypto" else 7


def mercato(guida_h1: pl.DataFrame, tutte_h1: list[pl.DataFrame], giorno: int = 24) -> pl.DataFrame:
    """BTC (o SPY) e quota di asset in salita. Una serie può avere la colonna `dentro`: conta solo dove è vera."""
    g = guida_h1.with_columns(a=atr(guida_h1))
    c, a = pl.col("c"), pl.col("a")
    g = g.select("close_ts", mercato_4h=(c - c.shift(4)) / (a * 2), mercato_24h=(c - c.shift(giorno)) / (a * math.sqrt(giorno)),
                 mercato_trend=(c - c.rolling_mean(200)) / a, mercato_volatilita=a / a.rolling_mean(500, min_samples=100),
                 rend_guida=c / c.shift() - 1)
    parti = []
    for d in tutte_h1:
        x = d.with_columns(su=(c > c.shift(giorno)).cast(pl.Int64), sotto=pl.col("c").shift(giorno).is_not_null())
        parti.append(x.filter(pl.col("sotto") & (pl.col("dentro") if "dentro" in x.columns else pl.lit(True))).select("close_ts", "su"))
    b = pl.concat(parti).group_by("close_ts").agg(pl.col("su").sum(), n=pl.len()).select(
        "close_ts", mercato_ampiezza=pl.col("su") / pl.col("n") - 0.5)
    return g.join(b, on="close_ts", how="left").sort("close_ts")


def _somma_funding(q: pl.DataFrame, f: pl.DataFrame | None) -> pl.DataFrame:
    """Funding pagato nelle ultime 24 e 72 ore, in punti base. Vuoto se manca."""
    if f is None or f.is_empty():
        return q.with_columns(f24=pl.lit(None, pl.Float64), f72=pl.lit(None, pl.Float64))
    f = f.sort("ts").select(fts="ts", cum=pl.col("rate").cum_sum() * 1e4)
    q = q.with_columns(t24=pl.col("t") - DAY, t72=pl.col("t") - 3 * DAY)
    for col, n in (("t", "x0"), ("t24", "x24"), ("t72", "x72")):
        q = q.sort(col).join_asof(f.rename({"cum": n, "fts": f"f_{n}"}), left_on=col, right_on=f"f_{n}", strategy="backward")
    fresco = pl.col("f_x0") > pl.col("t24")
    return q.with_columns(f24=pl.when(fresco).then(pl.col("x0") - pl.col("x24")),
                          f72=pl.when(fresco).then((pl.col("x0") - pl.col("x72")) / 3)).drop("t24", "t72", "x0", "x24", "x72", "f_x0", "f_x24", "f_x72")


def _borsa_usa(giorni: list[int]) -> pl.DataFrame:
    return pl.DataFrame([(g, session_open(g, "us") if (g // DAY + 3) % 7 < 5 else None) for g in giorni],
                        schema={"g": pl.Int64, "apre": pl.Int64}, orient="row")


def calcola(q: pl.DataFrame, barre: dict[str, pl.DataFrame], merc: pl.DataFrame, funding: pl.DataFrame | None,
            classe: str) -> pl.DataFrame:
    """Le variabili di ogni riga di q (`t, lato, fonte, rif, rango`), nello stesso ordine."""
    ore = ore_al_giorno(classe)
    h = _tavola_ore(barre["1h"], ore)
    corr = (h.select("close_ts", "rend1").join(merc.select("close_ts", "rend_guida"), on="close_ts").sort("close_ts")
            .with_columns(correlazione=pl.rolling_corr("rend1", "rend_guida", window_size=168, min_samples=60)).select("close_ts", "correlazione"))
    x = q.select("t", "lato", "fonte", "rif", "rango").with_columns(_i=pl.int_range(pl.len()), _g=pl.col("t") // DAY * DAY)
    x = _somma_funding(x, funding).sort("t")
    giorno = barre["1d"] if "1d" in barre else barre["1h"].clear()
    for tab in (h.drop("rend1"), _tavola_giorni(giorno), profilo(barre["1h"], q["t"].min()), corr, merc.drop("rend_guida")):
        x = x.join_asof(tab.sort("close_ts"), left_on="t", right_on="close_ts", strategy="backward").drop("close_ts", strict=False)
    parti = [y.join_asof(tavola(barre[rif]).drop("ts", "vol", "o", "h", "l"), left_on="t", right_on="close_ts", strategy="backward").drop("close_ts", strict=False)
             for (rif,), y in x.partition_by("rif", as_dict=True, maintain_order=True).items()]
    x = pl.concat(parti).join(_borsa_usa(x["_g"].unique().to_list()), left_on="_g", right_on="g", how="left")
    a, p, s, lungo = pl.col("atr"), pl.col("c1"), pl.col("lato"), pl.col("lato") > 0
    grezze = {n: pl.col(n) for n in CON_SEGNO if n in x.columns} | {
        "distanza_vwap": (p - pl.col("vwap")) / a, "distanza_poc": (p - pl.col("poc")) / a, "canale_veloce": (p - pl.col("veloce")) / a,
        "canale_lento": (p - pl.col("lento")) / a, "canali_distanza": pl.col("canali") / a, "canali_variazione": pl.col("canali_var") / a,
        "funding_24h": pl.col("f24"), "funding_3g": pl.col("f72"), "forza_relativa": pl.col("giorno1") - pl.col("mercato_24h")}
    x = x.with_columns(_va_su=(pl.col("vah") - p) / a, _va_giu=(p - pl.col("val")) / a)
    due = {"ombra_contro": ("ombra_alta", "ombra_bassa"), "spazio_avanti_20": ("sopra_20", "sotto_20"),
           "spazio_avanti_100": ("sopra_100", "sotto_100"), "va_avanti": ("_va_su", "_va_giu")}
    coppie = {}
    for davanti, dietro in COPPIE:
        su, giu = due[davanti]
        coppie[davanti] = pl.when(lungo).then(pl.col(su)).otherwise(pl.col(giu))
        coppie[dietro] = pl.when(lungo).then(pl.col(giu)).otherwise(pl.col(su))
    ora, giorno_s = pl.col("t") % DAY / DAY * 2 * math.pi, (pl.col("t") // DAY + 3) % 7 / 7 * 2 * math.pi
    aperta = (pl.col("t") >= pl.col("apre")) & (pl.col("t") < pl.col("apre") + 13 * H1 // 2)
    x = x.with_columns(**{n: e * s for n, e in grezze.items()}, **coppie, classe=pl.lit(classe),
                       ora_sin=ora.sin(), ora_cos=ora.cos(), giorno_sin=giorno_s.sin(), giorno_cos=giorno_s.cos(),
                       borsa_usa=aperta.fill_null(False).cast(pl.Int8))
    return x.sort("_i").select(INGRESSO).with_columns(pl.col(pl.Float64).fill_nan(None))
