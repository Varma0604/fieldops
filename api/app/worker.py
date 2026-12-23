"""Redis Streams consumer for requested inventory pulls. Enqueue only from a trusted CLI."""

import argparse
import json
import os
import socket
import time
import uuid

import httpx
import redis

QUEUE = "fieldops:pulls"
GROUP = "connectors"


def connect():
    return redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)


def enqueue(r, offset, limit):
    if offset < 0 or not 1 <= limit <= 5000:
        raise ValueError("invalid page")
    return r.xadd(QUEUE, {"offset": offset, "limit": limit})


def process(r, job_id, page):
    headers = (
        {"Authorization": "Bearer " + os.environ["OPERATOR_TOKEN"]}
        if os.getenv("OPERATOR_TOKEN")
        else {}
    )
    result_key = "fieldops:result:" + job_id
    try:
        url = os.environ["API_URL"] + "/tenants/harbor-retail/pull"
        with httpx.Client(timeout=90, trust_env=False) as client:
            response = client.post(url, params=page, headers=headers)
            response.raise_for_status()
            result = {"status": "complete", "counts": response.json()["counts"]}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        result = {"status": "failed", "error": type(exc).__name__}
    with r.pipeline(transaction=True) as pipe:
        pipe.set(result_key, json.dumps(result), ex=86400)
        pipe.xack(QUEUE, GROUP, job_id)
        pipe.xdel(QUEUE, job_id)
        pipe.execute()
    print(job_id, result, flush=True)


def run(r):
    try:
        r.xgroup_create(QUEUE, GROUP, id="0", mkstream=True)
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise
    consumer = socket.gethostname() + "-" + uuid.uuid4().hex[:8]
    cursor = "0-0"
    while True:
        recovered = r.xautoclaim(QUEUE, GROUP, consumer, 120000, cursor, count=1)
        cursor, entries = recovered[:2]
        if not entries:
            batches = r.xreadgroup(GROUP, consumer, {QUEUE: ">"}, count=1, block=2000)
            entries = batches[0][1] if batches else []
        for job, page in entries:
            process(r, job, page)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["run", "enqueue"], default="run", nargs="?")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--wait", action="store_true")
    opt = parser.parse_args()
    r = connect()
    if opt.action == "run":
        run(r)
    else:
        job = enqueue(r, opt.offset, opt.limit)
        print(job, flush=True)
        if opt.wait:
            for _ in range(1200):
                msg = r.get("fieldops:result:" + job)
                if msg:
                    print(msg)
                    if json.loads(msg)["status"] != "complete":
                        raise SystemExit(1)
                    break
                time.sleep(0.1)
            else:
                raise SystemExit("timed out awaiting worker")
