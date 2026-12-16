from xml.etree import ElementTree
from . import get, result, SchemaError
from .. import settings

async def fetch():
    key = settings().get("NEWS_API_KEY")
    if key:
        r = await get("https://newsapi.org/v2/everything", headers={"X-Api-Key":key},
                      params={"q":"bitcoin OR ethereum OR solana","sortBy":"publishedAt","pageSize":5})
        return result("NewsAPI", [{"title":a["title"],"url":a["url"],"published":a["publishedAt"]}
                                  for a in r.json()["articles"]])
    r = await get("https://www.coindesk.com/arc/outboundfeeds/rss/", follow_redirects=True)
    channel = ElementTree.fromstring(r.content).find("channel")
    if channel is None:
        raise SchemaError("Feed RSS sin canal")
    news = []
    for item in channel.findall("item")[:5]:
        fields = [item.findtext(k) for k in ("title","link","pubDate")]
        if not all(fields):
            raise SchemaError("Noticia incompleta")
        news.append(dict(zip(("title","url","published"),fields)))
    return result("CoinDesk",news)
