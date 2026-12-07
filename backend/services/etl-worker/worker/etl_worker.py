import json
import os
import time

from kafka import KafkaConsumer
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import NoBrokersAvailable, TopicAlreadyExistsError

from data.process.data_processing import process_message

# One consumer group per topic. The five shop consumers used to share "etl-worker-group" while each
# subscribed to a different topic: on a fresh Kafka (topics not created yet) every topic the crawler
# created triggered a rebalance of all five, and the group never settled until the worker was
# restarted (staging run 07/12/2026). Separate groups cannot disturb each other.
GROUP_PREFIX = os.environ.get("KAFKA_GROUP_PREFIX", "etl-worker")
BROKER_WAIT_S = float(os.environ.get("KAFKA_BROKER_WAIT_S", "300"))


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
        value_deserializer=lambda msg: json.loads(msg.decode('utf-8'))
    ), f"consumer {topic_name}")
    print(f"Connected to Topic {topic_name} (group {group_id_for(topic_name)})", flush=True)

    return consumer

def start_worker(consumer: KafkaConsumer):
    """Consume forever. A bad message is logged and skipped: before, the first exception
    ended the loop and the thread stopped consuming its topic until the next restart."""
    for message in consumer:
        try:
            process_message(message.value)
        except Exception as e:
            print(f"Error in Kafka consumer worker (topic {message.topic}, offset {message.offset}, skipped): "
                  f"{type(e).__name__}: {e}", flush=True)
