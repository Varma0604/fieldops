import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from fastapi.testclient import TestClient

from app.main import app
from tools.fixture import fixture

client = TestClient(app)
base = "/tenants/northstar-logistics/"
retail = "/tenants/harbor-retail/"


def send(i, **edit):
    r = next(fixture("northstar-logistics", 1, i))
    r.update(edit)
    return client.post(base + "ingest", json={"source": "csv", "record": r}).json()


def test_concurrent_identity():
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(send, [25] * 12))
    assert sum(r["status"] == "ACCEPTED" for r in rows) == 1
    assert sum(r["status"] == "DUPLICATE" for r in rows) == 11
    assert send(25, origin_hub="NYC")["status"] == "REVIEW"
    retry = client.post(f"/records/{rows[0]['id']}/replay").json()
    assert retry["source"] == "csv" and retry["status"] == "DUPLICATE"


def test_correction_and_drift():
    x = send(24, origin_hub="", surprise="drift")
    assert x["status"] == "REVIEW" and len(x["errors"]) >= 2
    path = f"/records/{x['id']}/replay"
    assert (
        client.post(
            path, json={"record": next(fixture("northstar-logistics", 1, 28))}
        ).status_code
        == 422
    )
    result = client.post(
        path, json={"record": next(fixture("northstar-logistics", 1, 24))}
    ).json()
    assert result["status"] == "REPLAYED" and result["replayed_from"] == x["id"]
    assert client.post(path).status_code == 409
    assert send(24)["status"] == "DUPLICATE"


def test_csv():
    doc = "po_id,warehouse,item_code,ordered_at,quantity\n" + (
        "A,SF,X,2026-10-10T00:00:00Z,42\n" * 2
    )
    r = client.post(
        retail + "csv?source=purchase-orders", files={"file": ("a.csv", doc)}
    ).json()
    assert r["counts"]["ACCEPTED"] == 1 and r["counts"]["DUPLICATE"] == 1
    assert (
        client.post(base + "csv", files={"file": ("a.csv", "a,a\n1,1")}).status_code
        == 422
    )


def test_inventory(monkeypatch):
    monkeypatch.setenv("HARBOR_INVENTORY_URL", "http://inventory/inventory")
    # Patch only the outbound client via its transport.
    data = list(fixture("harbor-retail", 2))
    data[1]["available_units"] = True
    monkeypatch.setattr(
        httpx.HTTPTransport,
        "handle_request",
        lambda self, r: httpx.Response(200, json=data),
    )
    r = client.post(retail + "pull").json()["counts"]
    assert r["ACCEPTED"] == 1 and r["REVIEW"] == 1
    assert client.post(retail + "pull").json()["counts"]["DUPLICATE"] == 1
    assert client.get(retail + "reconciliation").json()["alerts"]["mismatch"] == 1


def test_webhook(monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "sample-test-key")
    stamp = str(int(time.time()))
    record = next(fixture("northstar-logistics", 1, 25))
    del record["service_tier"]
    record["event_id"] = "NS-0000025"
    raw = json.dumps(record).encode()
    sig = hmac.new(
        b"sample-test-key",
        f"northstar-logistics.carrier.{stamp}.".encode() + raw,
        hashlib.sha256,
    ).hexdigest()
    headers = {"X-Timestamp": stamp, "X-Signature": "sha256=" + sig}
    for status in ("ACCEPTED", "DUPLICATE"):
        assert (
            client.post(base + "webhook", content=raw, headers=headers).json()[
                "record"
            ]["status"]
            == status
        )
    assert (
        client.post(base + "webhook", content=raw + b" ", headers=headers).status_code
        == 401
    )
    assert (
        client.post(
            base + "webhook", content=raw, headers={**headers, "X-Timestamp": "1"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            base + "ingest", json={"source": "carrier", "record": record}
        ).status_code
        == 403
    )


def test_roles(monkeypatch):
    monkeypatch.setenv("VIEWER_TOKEN", "readonly")
    h = {"Authorization": "Bearer readonly"}
    assert client.get(base + "reconciliation", headers=h).status_code == 200
    assert client.get(base + "records", headers=h).status_code == 403
    assert client.post("/records/1/replay", headers=h).status_code == 403
    assert client.get("/tenants").status_code == 403


def test_tenant_isolation():
    slug = "second-logistics"
    cfg = dict(
        tenant=slug,
        name="test",
        industry="test",
        sources={
            "csv": {
                "adapter": "csv",
                "id": "shipment_ref",
                "mapping": {
                    "occurred_at": "event_time",
                    "facility": "origin_hub",
                    "shipment_id": "shipment_ref",
                    "status": "carrier_state",
                    "priority": "service_tier",
                },
                "required": ["shipment_id"],
            }
        },
    )
    assert client.post("/tenants", json=cfg).status_code == 201
    assert (
        client.post(
            f"/tenants/{slug}/ingest",
            json={
                "source": "csv",
                "record": next(fixture("northstar-logistics", 1, 25)),
            },
        ).json()["status"]
        == "ACCEPTED"
    )
