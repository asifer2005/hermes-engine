import csv
import datetime
from . import get, result
from .. import settings

async def fetch():
    key = settings().get("FRED_API_KEY")
    if key:
        r = await get("https://api.stlouisfed.org/fred/series/observations",
                      params={"api_key":key,"file_type":"json","series_id":"DFF","sort_order":"desc","limit":7})
        rows = [(x["date"],x["value"]) for x in r.json()["observations"]]
    else:
        start = datetime.date.today()-datetime.timedelta(days=14)
        r = await get("https://fred.stlouisfed.org/graph/fredgraph.csv",params={"id":"DFF","cosd":str(start)})
        rows = list(reversed(list(csv.reader(r.text.splitlines()))[1:]))
    for day,value in rows:
        if value not in ("","."):
            return result("FRED DFF",{"date":day,"rate_pct":float(value)})
    raise OSError("Sin observación DFF")
