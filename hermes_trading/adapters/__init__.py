import httpx

class SchemaError(ValueError):
    pass

async def get(url, **kwargs):
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(url, **kwargs)
        response.raise_for_status()
        return response

def result(source, data):
    return {"schema_version": 1, "source": source, "data": data}
