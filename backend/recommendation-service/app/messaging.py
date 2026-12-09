import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import pika
from pika.adapters.thread_safe_connection import Channel

from app.config import RABBITMQ_URL
from app.logger import logging

MAX_RETRIES = 2
PUBLISH_CONFIRM_TIMEOUT = 10.0


@dataclass(slots=True)
class _PendingConfirmation:
    done: threading.Event = field(default_factory=threading.Event)
    delivery_tag: int | None = None
    error: BaseException | None = None


def _parse_message(body: bytes | str) -> dict[str, Any]:
    message = body.decode() if isinstance(body, bytes) else body
    try:
        decoded = json.loads(message)
    except json.JSONDecodeError:
        return {"user_id": int(message)}
    if isinstance(decoded, dict):
        return decoded
    if isinstance(decoded, (int, str)) and not isinstance(decoded, bool):
        return {"user_id": int(decoded)}
    raise ValueError("RabbitMQ message must contain a JSON object or user ID")


class RabbitMQConnection:
    def __init__(self, url: str = RABBITMQ_URL, queue_name: str = "recommendations"):
        self.url = urlparse(url)
        self.queue_name = queue_name
        self.connection: pika.Connection | None = None
        self.channel: Channel | None = None
        self._publisher_channel: Channel | None = None
        self._confirmation_lock = threading.Lock()
        self._pending_confirmations: dict[int, _PendingConfirmation] = {}
        self._pending_confirmations_by_tag: dict[int, _PendingConfirmation] = {}
        self._publish_confirm_timeout = PUBLISH_CONFIRM_TIMEOUT
        self._consumer_stopped = threading.Event()
        self._connection_error: BaseException | None = None
        self._closing = False

    def connect(self) -> None:
        if self.url.username is None or self.url.password is None or self.url.hostname is None or self.url.port is None:
            raise ValueError("RabbitMQ URL must include username, password, host, and port")
        credentials = pika.PlainCredentials(self.url.username, self.url.password)
        parameters = pika.ConnectionParameters(
            host=self.url.hostname,
            port=self.url.port,
            credentials=credentials,
            virtual_host=self.url.path[1:] or "/",
            heartbeat=600,
            blocked_connection_timeout=300,
        )
        self._consumer_stopped.clear()
        self._connection_error = None
        self._closing = False
        self.connection = pika.Connection(parameters, on_close_callback=self._on_connection_closed)
        self.channel = self.connection.channel()
        self._publisher_channel = self.connection.channel()
        self.channel.queue_declare(queue=self.queue_name, durable=True, auto_delete=False)
        self.channel.queue_declare(queue=self.dead_letter_queue, durable=True, auto_delete=False)
        self._publisher_channel.confirm_delivery(self._on_delivery_confirmation)
        self.channel.basic_qos(prefetch_count=1)
        logging.info("RabbitMQ connection established")

    def close(self) -> None:
        self._closing = True
        self._consumer_stopped.set()
        if self.connection and self.connection.is_open:
            self.connection.close()
            logging.info("RabbitMQ connection closed")

    def _on_connection_closed(self, _connection: Any, reason: BaseException) -> None:
        if not self._closing:
            self._connection_error = reason
        self._consumer_stopped.set()
        with self._confirmation_lock:
            pending = list(self._pending_confirmations.values())
            self._pending_confirmations.clear()
            self._pending_confirmations_by_tag.clear()
            for confirmation in pending:
                confirmation.error = reason
                confirmation.done.set()

    def _on_delivery_confirmation(self, method_frame: Any) -> None:
        method = method_frame.method
        delivery_tag = int(method.delivery_tag)
        with self._confirmation_lock:
            if method.multiple:
                tags = [tag for tag in self._pending_confirmations_by_tag if tag <= delivery_tag]
            else:
                tags = [delivery_tag]

            confirmations = [
                self._pending_confirmations_by_tag.pop(tag) for tag in tags if tag in self._pending_confirmations_by_tag
            ]
            for confirmation in confirmations:
                self._pending_confirmations.pop(id(confirmation), None)
                if isinstance(method, pika.spec.Basic.Nack):
                    confirmation.error = RuntimeError("RabbitMQ broker negatively acknowledged published message")
                confirmation.done.set()

    def _publish(self, channel: Channel, routing_key: str, body: bytes, properties: pika.BasicProperties) -> None:
        confirmation = _PendingConfirmation()
        confirmation_id = id(confirmation)
        with self._confirmation_lock:
            self._pending_confirmations[confirmation_id] = confirmation

        def on_publish(delivery_tag: int) -> None:
            with self._confirmation_lock:
                if confirmation_id not in self._pending_confirmations:
                    return
                confirmation.delivery_tag = delivery_tag
                self._pending_confirmations_by_tag[delivery_tag] = confirmation

        try:
            channel.basic_publish(
                exchange="",
                routing_key=routing_key,
                body=body,
                properties=properties,
                on_publish=on_publish,
            )
        except BaseException:
            with self._confirmation_lock:
                self._pending_confirmations.pop(confirmation_id, None)
                if confirmation.delivery_tag is not None:
                    self._pending_confirmations_by_tag.pop(confirmation.delivery_tag, None)
            raise

        if not confirmation.done.wait(timeout=self._publish_confirm_timeout):
            with self._confirmation_lock:
                if not confirmation.done.is_set():
                    self._pending_confirmations.pop(confirmation_id, None)
                    if confirmation.delivery_tag is not None:
                        self._pending_confirmations_by_tag.pop(confirmation.delivery_tag, None)
                    raise TimeoutError(
                        f"RabbitMQ publisher confirmation timed out after {self._publish_confirm_timeout} seconds"
                    )

        if confirmation.error is not None:
            raise confirmation.error

    def send_message(self, message: dict[str, Any], routing_key: str, correlation_id: str | None = None) -> None:
        if not self._publisher_channel or not self._publisher_channel.is_open:
            raise RuntimeError("RabbitMQ connection not established")

        properties = pika.BasicProperties(
            delivery_mode=2, content_type="application/json", correlation_id=correlation_id
        )

        self._publish(
            channel=self._publisher_channel,
            routing_key=routing_key,
            body=json.dumps(message).encode(),
            properties=properties,
        )
        logging.debug(f"Message sent to {routing_key}")

    @property
    def dead_letter_queue(self) -> str:
        return f"{self.queue_name}.dlq"

    def _retry_or_dead_letter(
        self,
        ch: Channel,
        method: Any,
        properties: pika.BasicProperties,
        body: bytes,
        error: Exception,
    ) -> None:
        headers = dict(properties.headers or {})
        retry_count = int(headers.get("x-retry-count", 0))
        if retry_count < MAX_RETRIES:
            target_queue = self.queue_name
            headers["x-retry-count"] = retry_count + 1
            logging.warning(
                "Retrying failed message: request_id=%s attempt=%s error=%s",
                properties.correlation_id,
                retry_count + 1,
                error,
            )
        else:
            target_queue = self.dead_letter_queue
            headers["x-final-error"] = type(error).__name__
            logging.error("Moving failed message to DLQ: request_id=%s", properties.correlation_id)

        retry_properties = pika.BasicProperties(
            content_type=properties.content_type,
            delivery_mode=2,
            correlation_id=properties.correlation_id,
            reply_to=properties.reply_to,
            message_id=properties.message_id,
            headers=headers,
        )
        try:
            if not self._publisher_channel or not self._publisher_channel.is_open:
                raise RuntimeError("RabbitMQ connection not established")
            self._publish(
                channel=self._publisher_channel,
                routing_key=target_queue,
                body=body,
                properties=retry_properties,
            )
        except BaseException:
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
            raise
        ch.basic_ack(delivery_tag=method.delivery_tag)

    def receive_message(
        self,
        callback: Callable[[dict[str, Any], pika.BasicProperties], dict[str, Any] | None],
    ) -> None:
        if not self.channel or not self.channel.is_open:
            raise RuntimeError("RabbitMQ connection not established")

        def wrapped_callback(ch: Channel, method: Any, properties: pika.BasicProperties, body: bytes) -> None:
            try:
                message = _parse_message(body)
                result = callback(message, properties)

                if result and properties.reply_to:
                    reply_to = properties.reply_to
                    correlation_id = properties.correlation_id
                    if isinstance(reply_to, bytes):
                        reply_to = reply_to.decode("utf-8")
                    if isinstance(correlation_id, bytes):
                        correlation_id = correlation_id.decode("utf-8")
                    self.send_message(message=result, routing_key=reply_to, correlation_id=correlation_id)
                ch.basic_ack(delivery_tag=method.delivery_tag)
            except Exception as e:
                logging.error(
                    "Message processing failed: request_id=%s error=%s",
                    properties.correlation_id,
                    e,
                )
                self._retry_or_dead_letter(ch, method, properties, body, e)

        self.channel.basic_consume(queue=self.queue_name, on_message_callback=wrapped_callback, auto_ack=False)
        logging.info(f"Listening to queue: {self.queue_name}")
        self._consumer_stopped.wait()
        if self._connection_error is not None:
            raise self._connection_error
