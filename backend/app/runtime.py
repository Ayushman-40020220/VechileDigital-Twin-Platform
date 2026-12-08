import asyncio
import json
import logging
import os
import threading
import time

import boto3
import redis
from botocore.config import Config

from app.aws_store import DynamoStore, RedisCache, S3Archive
from app.config import Settings, get_settings
from app.memory import MemoryArchive, MemoryCache, MemoryStore
from app.schemas import Reading
from app.service import TwinService

logger = logging.getLogger("twin.runtime")


def _boto_config(path_style: bool) -> Config:
    kwargs = {
        "connect_timeout": 3,
        "read_timeout": 8,
        "retries": {"max_attempts": 3},
    }
    if path_style:
        kwargs["s3"] = {"addressing_style": "path"}
    return Config(**kwargs)


def _aws_kwargs(settings: Settings, endpoint: str, path_style: bool = False) -> dict:
    kwargs = {
        "region_name": settings.aws_region,
        "config": _boto_config(path_style),
    }
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    if settings.aws_access_key_id:
        kwargs["aws_access_key_id"] = settings.aws_access_key_id
        kwargs["aws_secret_access_key"] = settings.aws_secret_access_key
    return kwargs


def build_runtime(settings: Settings | None = None) -> "Runtime":
    settings = settings or get_settings()
    if settings.dynamodb_endpoint or settings.s3_endpoint:
        os.environ["AWS_EC2_METADATA_DISABLED"] = "true"
    if settings.store_backend == "memory":
        return Runtime(settings, MemoryStore(), MemoryCache(), MemoryArchive())
    if settings.store_backend != "aws":
        raise ValueError(f"Unknown STORE_BACKEND '{settings.store_backend}'")
    if settings.cache_backend not in {"memory", "redis"}:
        raise ValueError(f"Unknown CACHE_BACKEND '{settings.cache_backend}'")
    dynamo = boto3.resource("dynamodb", **_aws_kwargs(settings, settings.dynamodb_endpoint))
    s3 = boto3.client("s3", **_aws_kwargs(settings, settings.s3_endpoint, path_style=True))
    cache = (
        RedisCache(redis.Redis.from_url(settings.redis_url, decode_responses=True))
        if settings.cache_backend == "redis"
        else MemoryCache()
    )
    store = DynamoStore(dynamo, settings.dynamodb_table_telemetry, settings.dynamodb_table_alerts)
    archive = S3Archive(s3, settings.s3_bucket, settings.aws_region)
    return Runtime(settings, store, cache, archive)


class Runtime:
    def __init__(self, settings, store, cache, archive):
        self.settings = settings
        self.store = store
        self.cache = cache
        self.archive = archive
        self.service = TwinService(settings, store, cache, archive)
        self.queue: asyncio.Queue[str] = asyncio.Queue()
        self.sockets = set()
        self.loop = None
        self._stop = threading.Event()
        self._subscribed = threading.Event()
        self._pubsub = None

    def startup(self) -> None:
        last_error = None
        for attempt in range(30):
            try:
                self.store.ensure()
                self.archive.ensure()
                self.cache.ping()
                last_error = None
                break
            except Exception as exc:
                last_error = exc
                logger.info("waiting for data stores (%s): %s", attempt + 1, exc)
                time.sleep(1)
        if last_error:
            raise last_error
        if self.settings.live_fanout and self.cache.uses_redis:
            threading.Thread(target=self._listen, name="twin-redis", daemon=True).start()
            if not self._subscribed.wait(10):
                raise TimeoutError("Redis live channel did not subscribe")

    def shutdown(self) -> None:
        self._stop.set()
        if self._pubsub is not None:
            try:
                self._pubsub.close()
            except Exception:
                logger.exception("closing redis subscription")

    def bind_loop(self, loop) -> None:
        self.loop = loop

    def ingest(self, readings: list[Reading]) -> dict:
        return self.service.ingest([reading.model_dump() for reading in readings], self.publish)

    def publish(self, event: dict) -> None:
        payload = json.dumps(event)
        if self.cache.uses_redis:
            self.cache.publish(payload)
            return
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, payload)

    def health(self) -> dict:
        store_name = "memory" if isinstance(self.store, MemoryStore) else "aws"
        archive_name = "s3" if isinstance(self.archive, S3Archive) else "memory"
        cache_name = "redis" if self.cache.uses_redis else "memory"
        return {
            "status": "ok",
            "store": store_name,
            "cache": cache_name,
            "archive": archive_name,
            "archive_ok": self.service.archive_ok,
        }

    async def fanout(self) -> None:
        while True:
            payload = await self.queue.get()
            dead = []
            for socket in list(self.sockets):
                try:
                    await socket.send_text(payload)
                except Exception:
                    dead.append(socket)
            for socket in dead:
                self.sockets.discard(socket)

    def _listen(self) -> None:
        while not self._stop.is_set():
            try:
                pubsub = self.cache.redis.pubsub()
                self._pubsub = pubsub
                pubsub.subscribe("twin.live")
                self._subscribed.set()
                for message in pubsub.listen():
                    if self._stop.is_set():
                        break
                    if message.get("type") != "message":
                        continue
                    data = message["data"]
                    if isinstance(data, bytes):
                        data = data.decode()
                    if self.loop is not None:
                        self.loop.call_soon_threadsafe(self.queue.put_nowait, data)
            except Exception:
                self._subscribed.clear()
                if self._stop.is_set():
                    break
                logger.exception("redis subscription dropped")
                time.sleep(1)
