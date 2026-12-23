from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_accepts_valid_logistics_record():
    response = client.post(
        "/tenants/northstar-logistics/ingest",
        json={
            "source": "csv",
            "record": {
                "shipment_ref": "S-1",
                "carrier_state": "IN_TRANSIT",
                "event_time": "2026-12-01T10:00:00Z",
                "origin_hub": "DAL",
                "service_tier": "EXPRESS",
            },
        },
    )
    assert response.status_code == 201 and response.json()["status"] == "ACCEPTED"


def test_routes_invalid_retail_record_to_review():
    response = client.post(
        "/tenants/harbor-retail/ingest",
        json={
            "record": {
                "item_code": "SKU-1",
                "available_units": "12",
                "snapshot_at": "2026-12-01",
            }
        },
    )
    assert response.json()["status"] == "REVIEW"
    assert any(item["field"] == "facility" for item in response.json()["errors"])


def test_replay_retains_audit_link():
    source = client.post(
        "/tenants/northstar-logistics/ingest",
        json={
            "record": {
                "shipment_ref": "",
                "carrier_state": "X",
                "event_time": "2026",
                "origin_hub": "DAL",
            }
        },
    ).json()
    replay = client.post(f"/records/{source['id']}/replay").json()
    assert replay["replayed_from"] == source["id"]
