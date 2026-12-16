from . import get, result
from .. import settings

async def fetch():
    key = settings().get("GLASSNODE_API_KEY")
    if key:
        r = await get("https://api.glassnode.com/v1/metrics/addresses/active_count",
                      params={"a":"BTC","api_key":key,"i":"24h"})
        last = r.json()[-1]
        return result("Glassnode", {"btc_active_addresses":int(last["v"]), "time":int(last["t"])})
    r = await get("https://blockstream.info/api/blocks/tip/height")
    return result("Blockstream", {"btc_height":int(r.text)})
