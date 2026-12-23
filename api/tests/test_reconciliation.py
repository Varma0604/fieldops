from datetime import datetime

from fastapi.testclient import TestClient
from app.main import app
from tools.fixture import fixture

client = TestClient(app)


def test_reconciliation_scoped_to_original_source():
    slug = "warehouse-two"
    root = f"/tenants/{slug}"
    src = dict(
        adapter="csv",
        id="shipment_ref",
        mapping={
            "occurred_at": "event_time",
            "status": "carrier_state",
            "facility": "origin_hub",
            "priority": "service_tier",
        },
        required=["status"],
    )
    config = dict(
        tenant=slug,
        name="Warehouse",
        industry="test",
        sources={"east": src, "west": src},
    )
    assert client.post("/tenants", json=config).status_code == 201

    def send(source, record):
        return (
            client.post(root + "/ingest", json={"record": record, "source": source})
            .raise_for_status()
            .json()
        )

    def reconcile():
        return client.get(root + "/reconciliation").raise_for_status().json()

    assert reconcile()["data_quality_score"] is None
    row = next(fixture("northstar-logistics", 1))
    for source in ["east", "west"]:
        assert send(source, row)["status"] == "ACCEPTED"
        assert send(source, row)["status"] == "DUPLICATE"
    review = send("east", dict(row, shipment_ref="E2", event_time="bad time"))
    stats = reconcile()
    assert stats["accepted"] == stats["duplicates"] == 2
    assert stats["review"] == 1 and stats["data_quality_score"] == 66.67
    assert stats["alerts"] == {"delayed": 2}
    assert (
        abs(
            (
                datetime.fromisoformat(
                    stats["sources"]["west"]["last_success"].replace("Z", "+00:00")
                )
                - datetime.now().astimezone()
            ).total_seconds()
        )
        < 60
    )
    result = client.post(
        f"/records/{review['id']}/replay", json={"record": dict(row, shipment_ref="E2")}
    ).json()
    assert result["status"] == "REPLAYED"
    assert reconcile()["data_quality_score"] == 100
    assert reconcile()["attempts"] == 6 and reconcile()["review"] == 0
    assert client.get(root + "/records?open_only=true").json() == []


def test_source_failure_metric():
    response = client.post(
        "/tenants/northstar-logistics/csv", files={"file": ("x.csv", "a,a\n1,1\n")}
    )
    assert response.status_code == 422
    scrape = client.get("/metrics").text
    assert (
        'fieldops_source_failures_total{source="csv",tenant="northstar-logistics"}'
        in scrape
    )
    assert (
        'fieldops_batch_seconds_count{source="csv",tenant="northstar-logistics"}'
        in scrape
    )
