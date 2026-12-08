"""News providers with deterministic sentiment scoring.

The default ``mock`` provider produces stable, realistic headlines with no
network. The ``rss`` provider pulls Google News RSS via feedparser and falls
back to the mock provider when the network is unavailable.
"""

from __future__ import annotations

import asyncio
import calendar
import logging
import random
import re
import time
from urllib.parse import quote_plus

from ..capital.client import _seed_for
from ..config import settings

logger = logging.getLogger("moneygame.news")

POSITIVE_WORDS = {
    "surge", "rally", "gain", "gains", "growth", "record", "beats", "upgrade",
    "strong", "bullish", "profit", "rise", "soar", "outperform", "optimism",
    "inflow", "inflows", "boost", "rebound", "positive", "maximo", "sube",
}
NEGATIVE_WORDS = {
    "drop", "fall", "falls", "plunge", "loss", "losses", "downgrade", "weak",
    "bearish", "recession", "fear", "selloff", "decline", "slump", "risk",
    "outflow", "outflows", "lawsuit", "miss", "cut", "cuts", "negative",
    "cae", "presionan", "recorte", "decepcionar",
}


def score_sentiment(text: str) -> float:
    """Deterministic lexicon sentiment in [-1, 1]."""
    tokens = re.findall(r"[a-záéíóúñ]+", text.lower())
    positives = sum(1 for token in tokens if token in POSITIVE_WORDS)
    negatives = sum(1 for token in tokens if token in NEGATIVE_WORDS)
    total = positives + negatives
    if total == 0:
        return 0.0
    return round((positives - negatives) / total, 4)


class BaseNewsProvider:
    async def fetch(self, epic: str, name: str, symbol: str) -> list[dict]:
        raise NotImplementedError


POSITIVE_TEMPLATES = [
    "{name} registra entradas netas y supera las estimaciones del trimestre",
    "Los analistas elevan el precio objetivo de {symbol} tras datos solidos",
    "El flujo de capital hacia {name} crece y apunta a nuevos maximos",
    "{name} sorprende con margenes fuertes y mejora su perspectiva",
]
NEGATIVE_TEMPLATES = [
    "{name} cae tras decepcionar en sus resultados trimestrales",
    "Las salidas de capital presionan a {symbol} durante la sesion",
    "Recortes de previsiones lastran el sentimiento sobre {name}",
    "{name} retrocede por el temor a una desaceleracion del sector",
]
NEUTRAL_TEMPLATES = [
    "{name} cotiza lateral a la espera de los datos macroeconomicos",
    "Volumen estable en {symbol} sin catalizadores claros",
    "{name} se mantiene en rango mientras el mercado digiere noticias",
]
SOURCE_POOL = ["Reuters", "Bloomberg", "MarketWatch", "Yahoo Finance", "Investing.com"]


class MockNewsProvider(BaseNewsProvider):
    async def fetch(self, epic: str, name: str, symbol: str) -> list[dict]:
        today = time.strftime("%Y-%m-%d")
        rng = random.Random(_seed_for(epic, today))
        count = rng.randint(3, 5)
        now = int(time.time())
        items: list[dict] = []

        for _ in range(count):
            bucket = rng.random()
            if bucket < 0.45:
                template = rng.choice(POSITIVE_TEMPLATES)
            elif bucket < 0.80:
                template = rng.choice(NEGATIVE_TEMPLATES)
            else:
                template = rng.choice(NEUTRAL_TEMPLATES)

            title = template.format(name=name, symbol=symbol)
            summary = title + ". " + rng.choice(
                [
                    "Los inversores siguen de cerca el volumen y el flujo de capital.",
                    "El contexto macro y las tasas siguen marcando el animo del mercado.",
                    "La evolucion del sector sera clave en las proximas sesiones.",
                ]
            )
            items.append(
                {
                    "title": title,
                    "url": "",
                    "source": rng.choice(SOURCE_POOL),
                    "published_at": now - rng.randint(600, 86400),
                    "summary": summary,
                    "sentiment": score_sentiment(title + " " + summary),
                }
            )

        items.sort(key=lambda item: item["published_at"], reverse=True)
        return items


class RssNewsProvider(BaseNewsProvider):
    def __init__(self) -> None:
        self._fallback = MockNewsProvider()

    async def fetch(self, epic: str, name: str, symbol: str) -> list[dict]:
        try:
            items = await asyncio.to_thread(self._fetch_sync, name, symbol)
            if items:
                return items
            logger.warning("RSS sin resultados para %s; usando noticias mock", symbol)
        except Exception as exc:
            logger.warning("RSS fallo para %s (%s); usando noticias mock", symbol, exc)
        return await self._fallback.fetch(epic, name, symbol)

    def _fetch_sync(self, name: str, symbol: str) -> list[dict]:
        import feedparser  # local import so the dependency is optional

        query = quote_plus(f"{name} {symbol}")
        url = f"https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
        feed = feedparser.parse(url)
        now = int(time.time())
        items: list[dict] = []
        for entry in feed.entries[:8]:
            title = entry.get("title", "")
            summary = re.sub(r"<[^>]+>", "", entry.get("summary", ""))
            published_at = (
                int(calendar.timegm(entry.published_parsed))
                if entry.get("published_parsed")
                else now
            )
            source = ""
            if entry.get("source"):
                source = entry["source"].get("title", "")
            items.append(
                {
                    "title": title,
                    "url": entry.get("link", ""),
                    "source": source,
                    "published_at": published_at,
                    "summary": summary[:500],
                    "sentiment": score_sentiment(title + " " + summary),
                }
            )
        return items


def get_news_provider() -> BaseNewsProvider:
    if settings.news_provider.lower() == "rss":
        return RssNewsProvider()
    return MockNewsProvider()
