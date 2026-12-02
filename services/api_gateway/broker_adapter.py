"""
broker_adapter.py
─────────────────────────────────────────────────────────────────────────────
Unified Telemetry Message Broker Abstraction Layer.

Decouples ingestion and streaming pipelines from specific messaging technologies:
1. MQTT (Eclipse Mosquitto / AWS IoT Core)
2. Apache Kafka / Redpanda (High-throughput distributed event streaming)
3. AWS Kinesis Data Streams (Managed AWS stream ingestion)
4. InMemoryEventBus (Local zero-dependency event bus for testing & standalone mode)
─────────────────────────────────────────────────────────────────────────────
"""

import json
import logging
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("TelemetryBroker")


class TelemetryBrokerAdapter(ABC):
    """Abstract interface defining pub/sub contracts for telemetry brokers."""

    @abstractmethod
    def connect(self) -> bool:
        """Establish connection to broker."""
        pass

    @abstractmethod
    def disconnect(self) -> None:
        """Close connection cleanly."""
        pass

    @abstractmethod
    def publish(
        self, channel: str, message: Dict[str, Any], partition_key: Optional[str] = None
    ) -> bool:
        """Publish structured telemetry message to specified channel/topic/stream."""
        pass

    @abstractmethod
    def subscribe(self, channel: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        """Subscribe callback handler to specified channel."""
        pass


class InMemoryEventBus(TelemetryBrokerAdapter):
    """In-memory event broker for decoupled pub/sub with zero external dependencies."""

    def __init__(self) -> None:
        self.subscribers: Dict[str, List[Callable[[str, Dict[str, Any]], None]]] = defaultdict(list)
        self.connected = False
        self.published_messages: List[Dict[str, Any]] = []

    def connect(self) -> bool:
        self.connected = True
        return True

    def disconnect(self) -> None:
        self.connected = False
        self.subscribers.clear()

    def publish(
        self, channel: str, message: Dict[str, Any], partition_key: Optional[str] = None
    ) -> bool:
        if not self.connected:
            return False
        record = {
            "channel": channel,
            "partition_key": partition_key,
            "data": message,
        }
        self.published_messages.append(record)
        for callback in self.subscribers.get(channel, []):
            try:
                callback(channel, message)
            except Exception as e:
                logger.error(f"Error in subscriber callback for {channel}: {e}")
        return True

    def subscribe(self, channel: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        self.subscribers[channel].append(callback)


class KinesisBrokerAdapter(TelemetryBrokerAdapter):
    """Adapter for AWS Kinesis Data Streams."""

    def __init__(
        self,
        stream_name: str = "DroneDataStream",
        region: str = "us-east-1",
        client: Optional[Any] = None,
    ) -> None:
        self.stream_name = stream_name
        self.region = region
        self.client = client
        self.connected = False

    def connect(self) -> bool:
        if self.client is None:
            try:
                import boto3

                self.client = boto3.client("kinesis", region_name=self.region)
            except Exception as e:
                logger.warning(f"Failed to instantiate Kinesis client: {e}")
                return False
        self.connected = True
        return True

    def disconnect(self) -> None:
        self.connected = False

    def publish(
        self, channel: str, message: Dict[str, Any], partition_key: Optional[str] = None
    ) -> bool:
        if not self.connected or self.client is None:
            return False
        pk = partition_key or str(message.get("drone_id", message.get("device_id", "default_pk")))
        try:
            payload = json.dumps(message).encode("utf-8")
            self.client.put_record(
                StreamName=channel or self.stream_name,
                Data=payload,
                PartitionKey=pk,
            )
            return True
        except Exception as e:
            logger.error(f"Kinesis put_record error: {e}")
            return False

    def subscribe(self, channel: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        raise NotImplementedError("Kinesis subscription requires shard consumer worker")


class MQTTBrokerAdapter(TelemetryBrokerAdapter):
    """Adapter for MQTT Brokers (Eclipse Mosquitto / AWS IoT Core)."""

    def __init__(
        self, host: str = "localhost", port: int = 1883, client: Optional[Any] = None
    ) -> None:
        self.host = host
        self.port = port
        self.client = client
        self.connected = False
        self.subscribers: Dict[str, List[Callable[[str, Dict[str, Any]], None]]] = defaultdict(list)

    @staticmethod
    def _topic_matches(pattern: str, topic: str) -> bool:
        """Match MQTT topic against subscription pattern supporting '+' and '#' wildcards."""
        if pattern == topic:
            return True
        p_parts = pattern.split("/")
        t_parts = topic.split("/")
        for idx, p in enumerate(p_parts):
            if p == "#":
                return True
            if idx >= len(t_parts):
                return False
            if p != "+" and p != t_parts[idx]:
                return False
        return len(p_parts) == len(t_parts)

    def _on_mqtt_message(self, _client: Any, _userdata: Any, msg: Any) -> None:
        """Decode incoming MQTT message and dispatch to matching subscribers."""
        topic = getattr(msg, "topic", "")
        raw_payload = getattr(msg, "payload", b"{}")
        try:
            text = (
                raw_payload.decode("utf-8") if isinstance(raw_payload, bytes) else str(raw_payload)
            )
            decoded = json.loads(text)
        except Exception as e:
            logger.error(f"Failed to decode MQTT payload on '{topic}': {e}")
            return

        for pattern, callbacks in list(self.subscribers.items()):
            if self._topic_matches(pattern, topic):
                for cb in callbacks:
                    try:
                        cb(topic, decoded)
                    except Exception as e:
                        logger.error(f"Subscriber error on '{topic}': {e}")

    def connect(self) -> bool:
        if self.client is None:
            try:
                import paho.mqtt.client as mqtt

                self.client = mqtt.Client()
                self.client.on_message = self._on_mqtt_message
                self.client.connect(self.host, self.port, 60)
                self.client.loop_start()
            except Exception as e:
                logger.warning(f"MQTT connect error: {e}")
                return False
        else:
            self.client.on_message = self._on_mqtt_message
        self.connected = True
        return True

    def disconnect(self) -> None:
        if self.client and hasattr(self.client, "loop_stop"):
            self.client.loop_stop()
            self.client.disconnect()
        self.connected = False

    def publish(
        self, channel: str, message: Dict[str, Any], partition_key: Optional[str] = None
    ) -> bool:
        if not self.connected or self.client is None:
            return False
        try:
            self.client.publish(channel, json.dumps(message))
            return True
        except Exception as e:
            logger.error(f"MQTT publish error: {e}")
            return False

    def subscribe(self, channel: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        self.subscribers[channel].append(callback)
        if self.client and hasattr(self.client, "subscribe"):
            self.client.subscribe(channel)


class KafkaBrokerAdapter(TelemetryBrokerAdapter):
    """Adapter for Apache Kafka / Redpanda distributed event streaming."""

    def __init__(
        self,
        bootstrap_servers: str = "localhost:9092",
        producer: Optional[Any] = None,
    ) -> None:
        self.bootstrap_servers = bootstrap_servers
        self.producer = producer
        self.connected = False
        self.subscribers: Dict[str, List[Callable[[str, Dict[str, Any]], None]]] = defaultdict(list)

    def connect(self) -> bool:
        if self.producer is None:
            try:
                from kafka import KafkaProducer

                self.producer = KafkaProducer(
                    bootstrap_servers=self.bootstrap_servers.split(","),
                    value_serializer=lambda v: json.dumps(v).encode("utf-8"),
                    key_serializer=lambda k: k.encode("utf-8") if k else None,
                )
            except Exception as e:
                logger.warning(f"Failed to instantiate KafkaProducer: {e}")
                return False
        self.connected = True
        return True

    def disconnect(self) -> None:
        if self.producer and hasattr(self.producer, "close"):
            self.producer.close()
        self.connected = False

    def publish(
        self, channel: str, message: Dict[str, Any], partition_key: Optional[str] = None
    ) -> bool:
        if not self.connected or self.producer is None:
            return False
        pk = partition_key or str(message.get("drone_id", message.get("device_id", "default_pk")))
        try:
            self.producer.send(channel, key=pk, value=message)
            return True
        except Exception as e:
            logger.error(f"Kafka publish error: {e}")
            return False

    def subscribe(self, channel: str, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        self.subscribers[channel].append(callback)


def create_broker_adapter(backend: str = "memory", **kwargs: Any) -> TelemetryBrokerAdapter:
    """Factory creating a configured TelemetryBrokerAdapter by backend identifier."""
    normalized = backend.strip().lower()
    if normalized == "memory":
        return InMemoryEventBus()
    if normalized == "mqtt":
        return MQTTBrokerAdapter(**kwargs)
    if normalized == "kafka":
        return KafkaBrokerAdapter(**kwargs)
    if normalized == "kinesis":
        return KinesisBrokerAdapter(**kwargs)
    raise ValueError(f"Unsupported broker backend: {backend}")
