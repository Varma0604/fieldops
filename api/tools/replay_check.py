from sqlalchemy import func, select

from app.core import Canonical, Sessions, Tenant, initialize, write_batch
from tools.fixture import fixture


def check():
    initialize()
    with Sessions.begin() as db:
        slug = "northstar-logistics"
        tenant = db.scalar(select(Tenant).where(Tenant.slug == slug))
        rows = list(fixture(slug, 100000))
        assert not db.scalar(select(func.count()).select_from(Canonical)), (
            "Requires a fresh database"
        )
        for outcome in ["ACCEPTED", "DUPLICATE"]:
            stats, _ = write_batch(db, tenant, "csv", rows)
            print(stats, flush=True)
            assert stats == {outcome: 100000}
            assert db.scalar(select(func.count()).select_from(Canonical)) == 100000


if __name__ == "__main__":
    check()
