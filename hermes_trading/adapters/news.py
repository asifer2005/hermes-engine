import httpx
from xml.etree import ElementTree
from xml.etree.ElementTree import ParseError
from . import get, result, SchemaError
from .. import settings

FEEDS = (("CoinDesk","https://www.coindesk.com/arc/outboundfeeds/rss/"),
         ("Cointelegraph","https://cointelegraph.com/rss"),
         ("Decrypt","https://decrypt.co/feed"))

async def fetch():
    key = settings().get("NEWS_API_KEY")
    if key:
        r = await get("https://newsapi.org/v2/everything", headers={"X-Api-Key":key},
                      params={"q":"bitcoin OR ethereum OR solana","sortBy":"publishedAt","pageSize":5})
        return result("NewsAPI", [{"title":a["title"],"url":a["url"],"published":a["publishedAt"]}
                                  for a in r.json()["articles"]])
    error = None
    for source, url in FEEDS:  # cadena de fallback: gana el primer feed que responda bien
        try:
            r = await get(url, follow_redirects=True)
            channel = ElementTree.fromstring(r.content).find("channel")
            if channel is None:
                raise SchemaError(f"Feed RSS sin canal ({source})")
            news = []
            for item in channel.findall("item")[:5]:
                fields = [item.findtext(k) for k in ("title","link","pubDate")]
                if not all(fields):
                    raise SchemaError("Noticia incompleta")
                news.append(dict(zip(("title","url","published"),fields)))
            return result(source,news)
        except (httpx.HTTPError,OSError,ParseError) as exc:
            error = exc  # este feed falló: probar el siguiente
    raise error  # todos fallaron: se propaga y cuenta para el circuito de loop.pull