"""News per moneta da fonti gratuite, senza chiavi: Google News RSS e i feed RSS delle principali testate crypto.

- Il nome completo della moneta (es. SOL → Solana) arriva da CoinGecko (gratuito) e viene salvato su disco per 7 giorni.
- Una news vale per la moneta solo se il titolo contiene il nome o il ticker (ticker in maiuscolo, parola intera).
- CryptoPanic resta facoltativo: si usa solo se è presente un token di un piano a pagamento.
Mostrati: titolo, fonte, orario, link (nessun riassunto nella v1).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from backend.config import DATA_DIR, config

log = logging.getLogger("news")
TTL = 600  # cache per moneta: 10 minuti
FEEDS_TTL = 300  # i feed delle testate si riscaricano ogni 5 minuti
NAMES_PATH = DATA_DIR / "coin_names.json"
NAMES_TTL = 7 * 86_400

FEEDS = {
    "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "Cointelegraph": "https://cointelegraph.com/rss",
    "Decrypt": "https://decrypt.co/feed",
    "The Block": "https://www.theblock.co/rss.xml",
    "CryptoSlate": "https://cryptoslate.com/feed/",
}

# ticker che sono anche parole comuni in inglese: per questi conta solo il nome completo
AMBIGUOUS = {"ONE", "GAS", "SUN", "MOVE", "ACT", "PEOPLE", "BAND", "MASK", "NOT", "ME", "BOND", "GOAT", "TRUMP",
             "DOG", "CAT", "AI", "USUAL", "LINK", "NEAR", "ATOM", "DOT", "GRASS", "MAGIC", "BLUR", "PRIME", "MEME",
             "COOKIE", "BIO", "WAL", "TON", "OP", "S", "W", "X", "T", "A", "J", "IP", "SAND", "MAJOR", "ZK", "UNI"}


# nomi di monete che sono anche parole comuni (italiano/inglese): non bastano da soli
COMMON_NAMES = {"sui", "ion", "max", "gas", "one", "near", "dot", "link", "sun", "move", "act", "band", "mask",
                "bond", "goat", "dog", "cat", "not", "me", "pi", "bio", "magic", "prime", "blur", "grass", "major",
                "usual", "people", "cookie", "status", "flow", "render", "core", "kite", "ultra", "chain", "space"}


def _parse_ts(s: str | None) -> int:
    try:
        return int(parsedate_to_datetime(s).astimezone(timezone.utc).timestamp() * 1000)
    except Exception:
        return int(time.time() * 1000)


class NewsService:
    def __init__(self):
        self.client = httpx.AsyncClient(timeout=12.0, follow_redirects=True,
                                        headers={"User-Agent": "Mozilla/5.0 (scanner-okx-local)"})
        self.cache: dict[str, tuple[float, list[dict]]] = {}
        self.sem = asyncio.Semaphore(3)
        self.last_error: str | None = None
        self.names: dict[str, str] = {}
        self._names_loaded = 0.0
        self._feed_items: list[dict] = []
        self._feeds_at = 0.0
        self._feeds_lock = asyncio.Lock()
        self._names_lock = asyncio.Lock()

    # ---------- nomi delle monete ----------
    async def _load_names(self):
        async with self._names_lock:
            if self.names and time.time() - self._names_loaded < NAMES_TTL:
                return
            if NAMES_PATH.exists():
                try:
                    d = json.loads(NAMES_PATH.read_text(encoding="utf-8"))
                    if time.time() - d.get("ts", 0) < NAMES_TTL:
                        self.names, self._names_loaded = d["names"], d["ts"]
                        return
                except Exception:
                    pass
            names: dict[str, str] = {}
            try:
                # le prime 1000 per capitalizzazione: a parità di ticker vince la più grande
                for page in range(1, 5):
                    r = await self.client.get("https://api.coingecko.com/api/v3/coins/markets",
                                              params={"vs_currency": "usd", "per_page": 250, "page": page})
                    if r.status_code != 200:
                        break
                    for c in r.json():
                        names.setdefault(c["symbol"].upper(), c["name"])
                    await asyncio.sleep(1.5)
            except Exception as e:
                log.warning("nomi CoinGecko: %s", e)
            if names:
                self.names, self._names_loaded = names, time.time()
                NAMES_PATH.write_text(json.dumps({"ts": self._names_loaded, "names": names}), encoding="utf-8")

    def coin_name(self, base: str) -> str | None:
        base = base.upper()
        if base.startswith("1000"):
            base = base[4:]
        return self.names.get(base)

    # ---------- filtro di pertinenza ----------
    def _matcher(self, base: str):
        name = self.coin_name(base)
        tick = base[4:] if base.startswith("1000") else base
        pats = []
        if name and len(name) >= 3 and name.lower() not in COMMON_NAMES:
            # nome proprio: maiuscole come scritte (evita "sui mercati", "near the top"...)
            pats.append(re.compile(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])"))
        if tick not in AMBIGUOUS and len(tick) >= 2:
            pats.append(re.compile(rf"(?<![A-Za-z0-9$]){re.escape(tick)}(?![A-Za-z0-9])"))  # maiuscolo esatto
            pats.append(re.compile(rf"\${re.escape(tick)}(?![A-Za-z0-9])", re.IGNORECASE))
        return lambda title: any(p.search(title) for p in pats)

    # ---------- API pubblica ----------
    async def for_currency(self, base: str, force: bool = False) -> list[dict]:
        base = base.upper()
        hit = self.cache.get(base)
        if hit and not force and time.time() - hit[0] < TTL:
            return hit[1]
        await self._load_names()
        async with self.sem:
            match = self._matcher(base)
            results = await asyncio.gather(self._google(base, match), self._feeds(match, force),
                                           self._cryptopanic(base) if config["cryptopanic_token"] else _empty())
        items: list[dict] = []
        seen: set[str] = set()
        for group in results:
            for i in group:
                key = re.sub(r"\W+", "", i["title"].lower())[:80]
                if key and key not in seen:
                    seen.add(key)
                    items.append(i)
        cutoff = time.time() * 1000 - 86_400_000
        items = sorted((i for i in items if i["ts"] >= cutoff), key=lambda i: i["ts"], reverse=True)[:25]
        self.cache[base] = (time.time(), items)
        return items

    async def _google(self, base: str, match) -> list[dict]:
        name = self.coin_name(base)
        tick = base[4:] if base.startswith("1000") else base
        terms = [f'"{name}"'] if name and name.lower() not in COMMON_NAMES else []
        if tick not in AMBIGUOUS:
            terms.append(f'"{tick}"')
        if not terms:
            return []
        q = f"({' OR '.join(terms)}) (crypto OR token OR coin OR blockchain) when:1d"
        try:
            r = await self.client.get("https://news.google.com/rss/search",
                                      params={"q": q, "hl": "it", "gl": "IT", "ceid": "IT:it"})
            r.raise_for_status()
            out = []
            for item in ET.fromstring(r.content).iter("item"):
                title = item.findtext("title") or ""
                src_el = item.find("source")
                src = src_el.text if src_el is not None and src_el.text else "Google News"
                if title.endswith(" - " + src):
                    title = title[: -len(src) - 3]
                if not match(title):
                    continue
                out.append({"title": title, "source": src, "ts": _parse_ts(item.findtext("pubDate")),
                            "url": item.findtext("link") or "", "sentiment": None, "provider": "google"})
            return out
        except Exception as e:
            self.last_error = f"Google News: {e}"
            return []

    async def _feeds(self, match, force: bool) -> list[dict]:
        async with self._feeds_lock:
            age = time.time() - self._feeds_at
            if age > FEEDS_TTL or (force and age > 90):
                async def one(src, url):
                    try:
                        r = await self.client.get(url)
                        r.raise_for_status()
                        return [{"title": (i.findtext("title") or "").strip(), "source": src,
                                 "ts": _parse_ts(i.findtext("pubDate")), "url": (i.findtext("link") or "").strip(),
                                 "sentiment": None, "provider": "rss"} for i in ET.fromstring(r.content).iter("item")]
                    except Exception as e:
                        log.warning("feed %s: %s", src, e)
                        return []
                groups = await asyncio.gather(*(one(s, u) for s, u in FEEDS.items()))
                items = [i for g in groups for i in g if i["title"]]
                if items:
                    self._feed_items, self._feeds_at = items, time.time()
        return [i for i in self._feed_items if match(i["title"])]

    async def _cryptopanic(self, base: str) -> list[dict]:
        """Solo con un token di un piano a pagamento CryptoPanic."""
        tok = config["cryptopanic_token"]
        for plan in ("growth", "developer", "enterprise"):
            url = f"https://cryptopanic.com/api/{plan}/v2/posts/"
            try:
                r = await self.client.get(url, params={"auth_token": tok, "currencies": base, "public": "true"})
                if r.status_code != 200:
                    continue
                out = []
                for p in r.json().get("results", []):
                    votes = p.get("votes") or {}
                    pos, neg = votes.get("positive", 0) or 0, votes.get("negative", 0) or 0
                    sentiment = None
                    if pos or neg:
                        sentiment = "positivo" if pos > neg else "negativo" if neg > pos else "neutro"
                    ts = datetime.fromisoformat(p["published_at"].replace("Z", "+00:00")).timestamp() * 1000
                    src = (p.get("source") or {}).get("title") or "CryptoPanic"
                    out.append({"title": p.get("title", ""), "source": src, "ts": int(ts),
                                "url": p.get("original_url") or p.get("url") or "", "sentiment": sentiment,
                                "provider": "cryptopanic"})
                return out
            except Exception as e:
                self.last_error = f"CryptoPanic: {e}"
        return []


async def _empty():
    return []


news = NewsService()
