"""Queue messages contain only a scan UUID, serialized as JSON (not pickle)."""
from collections.abc import Iterator
from uuid import UUID

from redis import Redis
from redis.exceptions import RedisError
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.serializers import JSONSerializer

from app.core.config import settings


class QueueUnavailable(Exception):
    pass


def job_id(scan_id: UUID) -> str:
    return f"vindex-scan-{scan_id}"


class ScanQueue:
    def __init__(self, connection: Redis, name: str):
        self.connection = connection
        self.queue = Queue(name, connection=connection, serializer=JSONSerializer)

    def enqueue(self, scan_id: UUID) -> None:
        try:
            self.queue.enqueue(
                "app.workers.scan_jobs.execute_scan_job", str(scan_id),
                job_id=job_id(scan_id), job_timeout=240,
                result_ttl=3600, failure_ttl=86400,
            )
        except RedisError as exc:
            raise QueueUnavailable() from exc

    def job_status(self, scan_id: UUID) -> str:
        try:
            job = Job.fetch(job_id(scan_id), connection=self.connection, serializer=JSONSerializer)
            status = job.get_status(refresh=True)
            return getattr(status, "value", str(status))
        except NoSuchJobError:
            return "missing"
        except RedisError as exc:
            raise QueueUnavailable() from exc

    def health(self) -> int:
        try:
            self.connection.ping()
            return self.queue.count
        except RedisError as exc:
            raise QueueUnavailable() from exc


def get_scan_queue() -> Iterator[ScanQueue]:
    connection = Redis.from_url(
        settings.redis_url, socket_connect_timeout=3, socket_timeout=5,
    )
    try:
        yield ScanQueue(connection, settings.scan_queue_name)
    finally:
        connection.close()
