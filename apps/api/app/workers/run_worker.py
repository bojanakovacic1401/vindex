"""Run a POSIX RQ worker in the Linux worker container."""
from redis import Redis
from rq import Queue, Worker
from rq.serializers import JSONSerializer

from app.core.config import settings


def main():
    connection = Redis.from_url(settings.redis_url, socket_connect_timeout=5)
    queue = Queue(settings.scan_queue_name, connection=connection, serializer=JSONSerializer)
    worker = Worker([queue], connection=connection, serializer=JSONSerializer)
    try:
        worker.work()
    finally:
        connection.close()


if __name__ == "__main__":
    main()
