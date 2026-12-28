import json
from typing import Optional
import pika
from app.config import EXCHANGE_NAME, RABBITMQ_HOST


def publish_event(
    routing_key: str, payload: dict, correlation_id: Optional[str] = None
) -> None:
    try:
        connection = pika.BlockingConnection(
            pika.ConnectionParameters(host=RABBITMQ_HOST, socket_timeout=3)
        )
        channel = connection.channel()
        channel.exchange_declare(
            exchange=EXCHANGE_NAME, exchange_type="topic", durable=True
        )
        channel.basic_publish(
            exchange=EXCHANGE_NAME,
            routing_key=routing_key,
            body=json.dumps(payload),
            properties=pika.BasicProperties(
                delivery_mode=2,
                correlation_id=correlation_id,
            ),
        )
        connection.close()
    except Exception as exc:
        print(f"RabbitMQ olay yayınlama hatası ({routing_key}): {exc}")