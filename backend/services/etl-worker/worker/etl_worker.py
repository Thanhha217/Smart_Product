import json
import os
import time

from kafka import KafkaConsumer
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import NoBrokersAvailable, TopicAlreadyExistsError

from data.process.data_processing import process_message
from data.process.data_transformer import CLIP_WAIT_S, wait_until_clip_ready

# One consumer group per topic. The five shop consumers used to share "etl-worker-group" while each
# subscribed to a different topic: on a fresh Kafka (topics not created yet) every topic the crawler
# created triggered a rebalance of all five, and the group never settled until the worker was
# restarted (staging run 07/12/2026). Separate groups cannot disturb each other.
GROUP_PREFIX = os.environ.get("KAFKA_GROUP_PREFIX", "etl-worker")
BROKER_WAIT_S = float(os.environ.get("KAFKA_BROKER_WAIT_S", "300"))

# kafka-python hands out up to max_poll_records messages per poll() and only polls again once all of
# them are processed. If that takes longer than max_poll_interval_ms (default 5 min) the consumer
# leaves its group, its offsets are not committed, and the whole batch is processed again after it
# rejoins (staging, 07/12/2026: every message ran twice). A message takes seconds normally (CLIP +
# CO2 + database), but a CLIP call may wait up to CLIP_WAIT_S for the provider, so: one message per
# poll, and an interval longer than that wait.
MAX_POLL_RECORDS = int(os.environ.get("KAFKA_MAX_POLL_RECORDS", "1"))
MAX_POLL_INTERVAL_MS = int(os.environ.get("KAFKA_MAX_POLL_INTERVAL_MS", str(int((CLIP_WAIT_S + 900) * 1000))))


def group_id_for(topic_name: str) -> str:
    return f"{GROUP_PREFIX}-{topic_name}"


def _retry(action, what: str, wait_s: float = BROKER_WAIT_S, sleep=time.sleep):
    """Run action() until Kafka answers: the worker may start before the broker is up
    (the live worker restarted in a loop on NoBrokersAvailable)."""
    deadline = time.monotonic() + wait_s
    delay = 2.0
    while True:
        try:
            return action()
        except NoBrokersAvailable:
            if time.monotonic() >= deadline:
                raise
            print(f"Kafka not reachable yet ({what}); retrying in {delay:.0f}s", flush=True)
            sleep(delay)
            delay = min(delay * 2, 30.0)


def ensure_topics(server_address: str, topic_names, admin_factory=KafkaAdminClient) -> list[str]:
    """Create the topics that do not exist yet (1 partition, like Kafka's auto-create).
    Returns the names it created."""
    admin = _retry(lambda: admin_factory(bootstrap_servers=server_address, client_id="etl-worker-setup"),
                   "admin client")
    try:
        missing = [t for t in topic_names if t and t not in set(admin.list_topics())]
        if missing:
            try:
                admin.create_topics([NewTopic(name=t, num_partitions=1, replication_factor=1) for t in missing])
            except TopicAlreadyExistsError:   # the crawler created it in between
                pass
            print(f"Created Kafka topics: {missing}", flush=True)
        return missing
    finally:
        admin.close()


def create_worker_for_shop(server_address: str, topic_name: str, consumer_factory=KafkaConsumer,
                           admin_factory=KafkaAdminClient):
    print(f"Connecting to Topic {topic_name} of server {server_address}", flush=True)
    ensure_topics(server_address, [topic_name], admin_factory=admin_factory)

    consumer = _retry(lambda: consumer_factory(
        topic_name,
        bootstrap_servers=server_address,
        auto_offset_reset='earliest',
        enable_auto_commit=True,
        group_id=group_id_for(topic_name),
        max_poll_records=MAX_POLL_RECORDS,
        max_poll_interval_ms=MAX_POLL_INTERVAL_MS,
        value_deserializer=lambda msg: json.loads(msg.decode('utf-8'))
    ), f"consumer {topic_name}")
    print(f"Connected to Topic {topic_name} (group {group_id_for(topic_name)})", flush=True)

    return consumer

def start_worker(consumer: KafkaConsumer, wait_ready=wait_until_clip_ready):
    """Consume forever. A bad message is logged and skipped: before, the first exception
    ended the loop and the thread stopped consuming its topic until the next restart.
    The first poll waits for clip-provider: before it the consumer has not joined its group yet,
    so waiting here cannot exceed max_poll_interval_ms."""
    wait_ready()
    for message in consumer:
        try:
            process_message(message.value)
        except Exception as e:
            print(f"Error in Kafka consumer worker (topic {message.topic}, offset {message.offset}, skipped): "
                  f"{type(e).__name__}: {e}", flush=True)
