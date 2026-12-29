"""Le variabili del giudice dette in parole semplici, a gruppi, per la bilancia dei motivi."""
from __future__ import annotations

GRUPPI: dict[str, tuple[str, dict[str, str]]] = {
    "mercato": ("Cosa fa Bitcoin", {
        "mercato_4h": "come si è mosso nelle ultime 4 ore", "mercato_24h": "come si è mosso nell’ultimo giorno",
        "mercato_trend": "quanto è lontano dalla sua media lunga", "mercato_ampiezza": "quante monete stanno salendo",
        "mercato_volatilita": "se è più agitato del solito", "correlazione": "quanto l’asset lo segue",
        "forza_relativa": "se l’asset va meglio o peggio"}),
    "tendenza": ("La tendenza dell’asset", {
        "mov_48": "il movimento delle ultime 48 candele", "distanza_ema21": "la distanza dalla EMA 21", "distanza_ema55": "la distanza dalla EMA 55",
        "distanza_media200": "la distanza dalla media a 200", "pendenza_ema55": "la pendenza della EMA 55",
        "canale_veloce": "la posizione nel canale veloce", "canale_lento": "la posizione nel canale lento",
        "canali_distanza": "la distanza fra i due canali", "canali_variazione": "i due canali che si allargano o si stringono",
        "mov_7g": "il movimento degli ultimi 7 giorni", "mov_30g": "il movimento degli ultimi 30 giorni",
        "distanza_ema50_1g": "la distanza dalla EMA 50 giornaliera"}),
    "spinta": ("La spinta delle ultime candele", {
        "corpo": "il corpo dell’ultima candela", "chiusura_nel_range": "dove ha chiuso l’ultima candela", "mov_1": "il movimento dell’ultima candela",
        "mov_6": "il movimento delle ultime 6 candele", "mov_12": "il movimento delle ultime 12 candele", "rsi14": "l’RSI a 14", "rsi3": "l’RSI a 3",
        "distanza_ema9": "la distanza dalla EMA 9", "ombra_contro": "un’ombra che respinge il trade", "ombra_favore": "un’ombra che lo sostiene",
        "ampiezza_candela": "la grandezza dell’ultima candela"}),
    "nervosismo": ("Quanto è agitato il prezzo", {
        "atr_pct": "quanto si muove in media una candela", "volatilita_regime": "se è più agitato del solito",
        "volatilita_breve_lunga": "se si sta agitando proprio adesso"}),
    "volume": ("Volume e scambi", {
        "volume_relativo": "il volume dell’ultima candela", "volume_stessa_ora": "il volume rispetto alla stessa ora", "rango": "il posto fra le crypto più scambiate"}),
    "livelli": ("I livelli vicini", {
        "distanza_vwap": "la distanza dal VWAP", "distanza_poc": "la distanza dal POC di 5 giorni",
        "spazio_avanti_20": "lo spazio fino al prossimo estremo", "spazio_dietro_20": "l’estremo alle spalle",
        "spazio_avanti_100": "lo spazio fino all’estremo di 100 candele", "spazio_dietro_100": "l’estremo di 100 candele alle spalle",
        "va_avanti": "lo spazio fino al bordo della value area", "va_dietro": "il bordo della value area alle spalle"}),
    "funding": ("Il funding", {"funding_24h": "quanto si è pagato nelle ultime 24 ore", "funding_3g": "quanto si è pagato negli ultimi 3 giorni"}),
    "orario": ("Ora e giorno", {"ora_sin": "l’ora", "ora_cos": "l’ora", "giorno_sin": "il giorno della settimana", "giorno_cos": "il giorno della settimana",
                                "borsa_usa": "se Wall Street è aperta"}),
    "segnale": ("Il segnale di partenza", {"fonte": "quale segnale è", "rif": "la durata della candela", "lato": "se è long o short", "classe": "che tipo di asset è"}),
}
