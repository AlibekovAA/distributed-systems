import json
from collections.abc import Generator
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest
from app.messaging import MAX_RETRIES, RabbitMQConnection, _parse_message
from pika import BasicProperties, spec


@pytest.fixture
def rabbit_connection() -> Generator[RabbitMQConnection, None, None]:
    connection = RabbitMQConnection(queue_name=f"recommendations-test-{uuid4().hex}")
    connection.connect()
    try:
        yield connection
    finally:
        if connection.channel and connection.channel.is_open:
            connection.channel.queue_delete(queue=connection.queue_name)
            connection.channel.queue_delete(queue=connection.dead_letter_queue)
        connection.close()


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b'{"user_id": 7}', {"user_id": 7}),
        (b"7", {"user_id": 7}),
        ('"7"', {"user_id": 7}),
    ],
)
def test_parse_message_accepts_current_and_legacy_formats(body: bytes | str, expected: dict[str, int]) -> None:
    assert _parse_message(body) == expected


def test_parse_message_rejects_unrelated_json_values() -> None:
    with pytest.raises(ValueError, match="JSON object or user ID"):
        _parse_message("[]")


@pytest.mark.parametrize("body", [b"true", b"not-a-number"])
def test_parse_message_rejects_invalid_scalar(body: bytes) -> None:
    with pytest.raises((TypeError, ValueError)):
        _parse_message(body)


def test_connect_declares_queues_and_send_message_round_trip(rabbit_connection: RabbitMQConnection) -> None:
    rabbit_connection.send_message({"user_id": 7}, rabbit_connection.queue_name, "request-1")
    assert rabbit_connection.channel is not None
    method, properties, body = rabbit_connection.channel.basic_get(rabbit_connection.queue_name, auto_ack=True)
    assert method is not None
    assert properties is not None
    assert body is not None
    assert properties.correlation_id == "request-1"
    assert json.loads(body) == {"user_id": 7}


def test_invalid_connection_url_is_rejected() -> None:
    with pytest.raises(ValueError, match="must include"):
        RabbitMQConnection("amqp://localhost").connect()


def test_connect_configures_consumer_and_publisher_channels() -> None:
    raw_connection = Mock()
    consumer_channel = Mock()
    publisher_channel = Mock()
    raw_connection.channel.side_effect = [consumer_channel, publisher_channel]

    with patch("app.messaging.pika.Connection", return_value=raw_connection) as connection_factory:
        connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
        connection.connect()

    connection_factory.assert_called_once()
    assert connection_factory.call_args.kwargs["on_close_callback"] == connection._on_connection_closed
    consumer_channel.queue_declare.assert_any_call(queue="recommendations", durable=True, auto_delete=False)
    consumer_channel.queue_declare.assert_any_call(queue="recommendations.dlq", durable=True, auto_delete=False)
    consumer_channel.basic_qos.assert_called_once_with(prefetch_count=1)
    publisher_channel.confirm_delivery.assert_called_once_with(connection._on_delivery_confirmation)


def test_operations_require_connection() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    with pytest.raises(RuntimeError, match="not established"):
        connection.send_message({}, "queue")
    with pytest.raises(RuntimeError, match="not established"):
        connection.receive_message(lambda _message, _properties: None)


def test_publish_waits_for_broker_ack() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    channel = Mock()

    def publish(**kwargs) -> None:
        kwargs["on_publish"](1)
        connection._on_delivery_confirmation(Mock(method=spec.Basic.Ack(delivery_tag=1, multiple=False)))

    channel.basic_publish.side_effect = publish
    connection._publish(channel, "recommendations", b"{}", BasicProperties())


def test_publish_raises_on_broker_nack() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    channel = Mock()

    def publish(**kwargs) -> None:
        kwargs["on_publish"](1)
        connection._on_delivery_confirmation(Mock(method=spec.Basic.Nack(delivery_tag=1, multiple=False)))

    channel.basic_publish.side_effect = publish
    with pytest.raises(RuntimeError, match="negatively acknowledged"):
        connection._publish(channel, "recommendations", b"{}", BasicProperties())


def test_publish_raises_on_confirmation_timeout() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    connection._publish_confirm_timeout = 0
    with pytest.raises(TimeoutError, match="confirmation timed out"):
        connection._publish(Mock(), "recommendations", b"{}", BasicProperties())


def test_connection_close_fails_pending_publish() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    channel = Mock()
    connection_error = RuntimeError("connection lost")

    def publish(**kwargs) -> None:
        kwargs["on_publish"](1)
        connection._on_connection_closed(None, connection_error)

    channel.basic_publish.side_effect = publish
    with pytest.raises(RuntimeError, match="connection lost"):
        connection._publish(channel, "recommendations", b"{}", BasicProperties())


def test_receive_message_stops_on_connection_error() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    channel = Mock()
    connection.channel = channel
    connection_error = RuntimeError("connection lost")
    channel.basic_consume.side_effect = lambda **_kwargs: connection._on_connection_closed(None, connection_error)

    with pytest.raises(RuntimeError, match="connection lost"):
        connection.receive_message(Mock())


def test_failed_message_is_retried_with_a_limit() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    consumer_channel = Mock()
    publisher_channel = Mock()
    connection._publisher_channel = publisher_channel
    connection._publish = Mock()  # type: ignore[method-assign]
    method = Mock(delivery_tag=7)
    properties = BasicProperties(
        content_type="application/json",
        correlation_id="request-1",
        reply_to="reply",
        message_id="message-1",
        headers={},
    )

    connection._retry_or_dead_letter(consumer_channel, method, properties, b"{}", RuntimeError("temporary"))

    publish = connection._publish.call_args.kwargs
    assert publish["channel"] is publisher_channel
    assert publish["routing_key"] == "recommendations"
    assert publish["properties"].headers["x-retry-count"] == 1
    assert publish["properties"].content_type == "application/json"
    assert publish["properties"].correlation_id == "request-1"
    assert publish["properties"].reply_to == "reply"
    assert publish["properties"].message_id == "message-1"
    consumer_channel.basic_ack.assert_called_once_with(delivery_tag=7)


def test_exhausted_message_is_sent_to_dlq() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    consumer_channel = Mock()
    publisher_channel = Mock()
    connection._publisher_channel = publisher_channel
    connection._publish = Mock()  # type: ignore[method-assign]
    method = Mock(delivery_tag=8)
    properties = BasicProperties(correlation_id="request-2", headers={"x-retry-count": MAX_RETRIES})

    connection._retry_or_dead_letter(consumer_channel, method, properties, b"{}", RuntimeError("failed"))

    publish = connection._publish.call_args.kwargs
    assert publish["channel"] is publisher_channel
    assert publish["routing_key"] == "recommendations.dlq"
    assert publish["properties"].headers["x-final-error"] == "RuntimeError"
    consumer_channel.basic_ack.assert_called_once_with(delivery_tag=8)


def test_publish_failure_requeues_original_message() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    consumer_channel = Mock()
    connection._publisher_channel = Mock()
    connection._publish = Mock(side_effect=RuntimeError("broker unavailable"))  # type: ignore[method-assign]
    method = Mock(delivery_tag=9)
    properties = BasicProperties(headers={})
    with pytest.raises(RuntimeError, match="broker unavailable"):
        connection._retry_or_dead_letter(consumer_channel, method, properties, b"{}", RuntimeError("failed"))
    consumer_channel.basic_nack.assert_called_once_with(delivery_tag=9, requeue=True)


def test_receive_message_acknowledges_successful_callback() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    channel = Mock()
    connection.channel = channel
    connection._publisher_channel = Mock()
    properties = BasicProperties(correlation_id="request-3", reply_to="reply")
    method = Mock(delivery_tag=10)

    def consume_once() -> None:
        callback = channel.basic_consume.call_args.kwargs["on_message_callback"]
        callback(channel, method, properties, b'{"user_id": 3}')
        connection._consumer_stopped.set()

    channel.basic_consume.side_effect = lambda **_kwargs: consume_once()
    connection.send_message = Mock()  # type: ignore[method-assign]
    callback = Mock(return_value={"recommendations": []})
    connection.receive_message(callback)

    callback.assert_called_once()
    channel.basic_ack.assert_called_once_with(delivery_tag=10)
    connection.send_message.assert_called_once_with(
        message={"recommendations": []}, routing_key="reply", correlation_id="request-3"
    )


def test_receive_message_retries_callback_error() -> None:
    connection = RabbitMQConnection(url="amqp://guest:guest@localhost:5672/")
    channel = Mock()
    connection.channel = channel
    connection._publisher_channel = Mock()
    properties = BasicProperties(correlation_id="request-4", headers={})
    method = Mock(delivery_tag=11)

    def consume_once() -> None:
        callback = channel.basic_consume.call_args.kwargs["on_message_callback"]
        callback(channel, method, properties, b'{"user_id": 4}')
        connection._consumer_stopped.set()

    channel.basic_consume.side_effect = lambda **_kwargs: consume_once()
    connection._publish = Mock()  # type: ignore[method-assign]
    connection.receive_message(Mock(side_effect=RuntimeError("failed")))
    assert connection._publish.call_args.kwargs["routing_key"] == connection.queue_name
    channel.basic_ack.assert_called_once_with(delivery_tag=11)
