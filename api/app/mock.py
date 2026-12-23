from fastapi import FastAPI, Query

from tools.fixture import fixture

app = FastAPI()


@app.get("/inventory")
def inventory(offset: int = Query(0, ge=0), limit: int = Query(1000, ge=1, le=5000)):
    return list(fixture("harbor-retail", limit, offset))
