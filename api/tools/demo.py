"""Populate a disposable demo database through the actual three adapters."""

import csv
import hashlib
import hmac
import io
import json
import os
import time

import httpx

from tools.fixture import fixture


def upload(c, path, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0])
    writer.writeheader()
    writer.writerows(rows)
    print(
        path,
        c.post(path, files={"file": ("fixture.csv", buf.getvalue())})
        .raise_for_status()
        .json()["counts"],
    )


if __name__ == "__main__":
    a = "/tenants/northstar-logistics"
    b = "/tenants/harbor-retail"
    h = (
        {"Authorization": "Bearer " + os.environ["OPERATOR_TOKEN"]}
        if os.getenv("OPERATOR_TOKEN")
        else {}
    )
    with httpx.Client(
        base_url=os.getenv("API_URL", "http://127.0.0.1:8000"),
        headers=h,
        trust_env=False,
        timeout=60,
    ) as c:
        rows = list(fixture("northstar-logistics", 1250))
        for i in range(6):
            rows[i]["origin_hub"] = ""
        upload(c, a + "/csv", rows)
        upload(c, a + "/csv", rows[10:35])
        orders = [
            dict(
                po_id=f"P-{i}",
                item_code=f"HB-{i}",
                quantity=1 + i if i > 2 else -1,
                warehouse="HOU",
                ordered_at="2026-12-01T10:00:00Z",
            )
            for i in range(120)
        ]
        upload(c, b + "/csv?source=purchase-orders", orders)
        print("rest", c.post(b + "/pull?limit=900").raise_for_status().json()["counts"])
        for i in range(24):
            row = dict(rows[i + 10], event_id=f"E-{i}")
            del row["service_tier"]
            row["carrier_state"] = "IN_TRANSIT"
            raw = json.dumps(row).encode()
            stamp = str(int(time.time()))
            sig = hmac.new(
                os.environ["WEBHOOK_SECRET"].encode(),
                f"northstar-logistics.carrier.{stamp}.".encode() + raw,
                hashlib.sha256,
            ).hexdigest()
            result = (
                c.post(
                    a + "/webhook",
                    headers={"X-Timestamp": stamp, "X-Signature": "sha256=" + sig},
                    content=raw,
                )
                .raise_for_status()
                .json()
            )
            assert result["counts"]["ACCEPTED"] + result["counts"]["DUPLICATE"] == 1
        print("24 signed carrier events delivered")
