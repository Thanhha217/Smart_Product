"""Reproduce, on a real Kafka broker, why a slow message made every message run twice
(staging run 07/12/2026), and show that the consumer settings in worker/etl_worker.py prevent it.

Time is scaled down so the run takes about a minute: max_poll_interval_ms is 10 s instead of 300 s,
and "processing" a message is a sleep of SLOW_S seconds instead of a CLIP / database call.

    python -m tools.poll_interval_repro --bootstrap kafka:9092

Each scenario reads N messages from its own temporary topic and its own consumer group, then prints
how many times each offset was processed. The topics are deleted at the end.
"""
import argparse
import json
import time
import uuid
from collections import Counter

from kafka import KafkaConsumer, KafkaProducer
from kafka.admin import KafkaAdminClient, NewTopic

N = 6
SLOW_S = 4.0
INTERVAL_MS = 10_000


def run(bootstrap: str, name: str, records: int, interval_ms: int, slow_s: float, run_s: float) -> Counter:
    topic = f"repro-{name}-{uuid.uuid4().hex[:8]}"
    admin = KafkaAdminClient(bootstrap_servers=bootstrap, client_id="repro")
    admin.create_topics([NewTopic(name=topic, num_partitions=1, replication_factor=1)])
    try:
        producer = KafkaProducer(bootstrap_servers=bootstrap, value_serializer=lambda v: json.dumps(v).encode())
        for i in range(N):
            producer.send(topic, {"i": i})
        producer.flush()
        producer.close()

        consumer = KafkaConsumer(topic, bootstrap_servers=bootstrap, group_id=f"{topic}-group",
                                 auto_offset_reset="earliest", enable_auto_commit=True,
                                 auto_commit_interval_ms=1000, session_timeout_ms=6000,
                                 heartbeat_interval_ms=2000, max_poll_records=records,
                                 max_poll_interval_ms=interval_ms, consumer_timeout_ms=1000)
        seen = Counter()
        deadline = time.monotonic() + run_s
        while time.monotonic() < deadline:
            for message in consumer:  # stops after 1 s without a message
                seen[message.offset] += 1
                time.sleep(slow_s)
                if time.monotonic() >= deadline:
                    break
        consumer.close()
        return seen
    finally:
        admin.delete_topics([topic])
        admin.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", default="kafka:9092")
    args = parser.parse_args()
    scenarios = [
        # name, max_poll_records, max_poll_interval_ms, seconds per message
        ("old-defaults", 500, INTERVAL_MS, SLOW_S),            # 6 x 4 s = 24 s between polls > 10 s
        ("one-per-poll", 1, INTERVAL_MS, SLOW_S),              # 4 s between polls < 10 s
        ("long-wait-old", 500, INTERVAL_MS, 2.5 * SLOW_S),      # one message waits 10 s (the CLIP wait)
        ("long-wait-new", 1, int(2.5 * SLOW_S * 1000 + 5000), 2.5 * SLOW_S),  # interval > that wait
    ]
    print(f"{N} messages per scenario; counts = times each offset was processed")
    for name, records, interval_ms, slow_s in scenarios:
        run_s = N * slow_s + 20
        seen = run(args.bootstrap, name, records, interval_ms, slow_s, run_s)
        twice = sorted(o for o, c in seen.items() if c > 1)
        print(f"{name:14s} max_poll_records={records:<3d} max_poll_interval_ms={interval_ms:<6d} "
              f"per_message={slow_s:>4.1f}s  processed={sum(seen.values()):2d} distinct={len(seen)} "
              f"repeated_offsets={twice}")


if __name__ == "__main__":
    main()
