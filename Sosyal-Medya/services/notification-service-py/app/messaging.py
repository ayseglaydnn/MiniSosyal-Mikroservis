import json
import threading
import time
import pika
from app.config import EXCHANGE_NAME, QUEUE_NAME, RABBITMQ_HOST
from app.service import create_notification_from_event

_stop_event = threading.Event()
_consumer_thread: threading.Thread | None = None


def _consumer_loop() -> None:
    routing_keys = ["user.followed", "post.liked", "post.commented"]

    while not _stop_event.is_set():
        connection = None
        try:
            connection = pika.BlockingConnection(
                pika.ConnectionParameters(host=RABBITMQ_HOST, heartbeat=60)
            )
            channel = connection.channel()
            channel.exchange_declare(
                exchange=EXCHANGE_NAME, exchange_type="topic", durable=True
            )
            channel.queue_declare(queue=QUEUE_NAME, durable=True)
            for key in routing_keys:
                channel.queue_bind(
                    exchange=EXCHANGE_NAME, queue=QUEUE_NAME, routing_key=key
                )
            channel.basic_qos(prefetch_count=10)
            print("Notification Service (Python) RabbitMQ dinlemeye başladı...")

            for method, _, body in channel.consume(QUEUE_NAME, inactivity_timeout=1):
                if _stop_event.is_set():
                    break
                if method is None:
                    continue

                try:
                    payload = json.loads(body.decode("utf-8"))
                    create_notification_from_event(payload)
                    channel.basic_ack(delivery_tag=method.delivery_tag)
                except Exception as exc:
                    print(f"Bildirim işleme hatası: {exc}")
                    channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)

        except Exception as exc:
            print(f"RabbitMQ bağlantı hatası, 3 sn sonra tekrar denenecek: {exc}")
            time.sleep(3)
        finally:
            if connection and connection.is_open:
                try:
                    connection.close()
                except Exception:
                    pass


def start_consumer() -> None:
    global _consumer_thread
    _stop_event.clear()
    _consumer_thread = threading.Thread(target=_consumer_loop, daemon=True)
    _consumer_thread.start()


def stop_consumer() -> None:
    _stop_event.set()
    if _consumer_thread:
        _consumer_thread.join(timeout=3)