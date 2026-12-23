def fixture(tenant, n, offset=0):
    for i in range(offset, offset + n):
        token = f"{i:07}"
        stamp = f"2026-12-01T10:{i % 60:02}:00Z"
        if tenant == "northstar-logistics":
            yield dict(
                shipment_ref="NS-" + token,
                event_time=stamp,
                origin_hub="DAL",
                carrier_state="DELAYED" if i % 17 == 0 else "DELIVERED",
                service_tier="GROUND",
            )
        elif tenant == "harbor-retail":
            yield dict(
                snapshot_id="SN-" + token,
                item_code="SKU-" + token,
                available_units=i % 100,
                expected_units=i % 100 + (i % 31 == 0),
                warehouse="WH1",
                snapshot_at=stamp,
            )
        else:
            raise ValueError(tenant)
