import logging

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from app.catalog import CATALOG
from app.serialize import public_item, to_ddb

logger = logging.getLogger("twin.aws")


def _create_table(client, name: str) -> None:
    try:
        client.create_table(
            TableName=name,
            AttributeDefinitions=[
                {"AttributeName": "vehicle_id", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "vehicle_id", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ResourceInUseException":
            raise
    client.get_waiter("table_exists").wait(
        TableName=name,
        WaiterConfig={"Delay": 1, "MaxAttempts": 30},
    )


class DynamoStore:
    def __init__(self, resource, telemetry_table: str, alerts_table: str):
        self.resource = resource
        self.client = resource.meta.client
        self.telemetry_table = telemetry_table
        self.alerts_table = alerts_table

    def ensure(self) -> None:
        existing = set(self.client.list_tables().get("TableNames", []))
        for name in (self.telemetry_table, self.alerts_table):
            if name not in existing:
                _create_table(self.client, name)

    def put_telemetry(self, item: dict) -> None:
        stored = to_ddb({**item, "sk": item["timestamp"]})
        self.resource.Table(self.telemetry_table).put_item(Item=stored)

    def recent(self, vehicle_id: str, limit: int) -> list[dict]:
        rows = self._query(self.telemetry_table, vehicle_id, limit)
        rows.reverse()
        return rows

    def latest(self, vehicle_id: str) -> dict | None:
        rows = self._query(self.telemetry_table, vehicle_id, 1)
        return rows[0] if rows else None

    def put_alert(self, alert: dict) -> None:
        stored = to_ddb({**alert, "sk": f"{alert['timestamp']}#{alert['alert_id']}"})
        self.resource.Table(self.alerts_table).put_item(Item=stored)

    def recent_alerts(self, vehicle_id: str, limit: int) -> list[dict]:
        return self._query(self.alerts_table, vehicle_id, limit)

    def list_alerts(self, limit: int, vehicle_id: str | None = None) -> list[dict]:
        ids = [vehicle_id] if vehicle_id else [vehicle["vehicle_id"] for vehicle in CATALOG]
        rows = []
        for vid in ids:
            rows.extend(self._query(self.alerts_table, vid, limit))
        rows.sort(key=lambda row: row["timestamp"], reverse=True)
        return rows[:limit]

    def _query(self, table_name: str, vehicle_id: str, limit: int) -> list[dict]:
        response = self.resource.Table(table_name).query(
            KeyConditionExpression=Key("vehicle_id").eq(vehicle_id),
            Limit=limit,
            ScanIndexForward=False,
            ConsistentRead=True,
        )
        return [public_item(item) for item in response.get("Items", [])]


class RedisCache:
    uses_redis = True

    def __init__(self, client):
        self.redis = client

    def ping(self) -> None:
        self.redis.ping()

    def set_latest(self, vehicle_id: str, snapshot: dict) -> None:
        self.redis.set(f"twin:latest:{vehicle_id}", _dump(snapshot))

    def get_latest(self, vehicle_id: str):
        raw = self.redis.get(f"twin:latest:{vehicle_id}")
        if raw is None:
            return None
        import json

        return json.loads(raw)

    def publish(self, payload: str) -> None:
        self.redis.publish("twin.live", payload)

    def remember_archive(self, key: str) -> None:
        self.redis.lpush("twin:archive", key)
        self.redis.ltrim("twin:archive", 0, 19)

    def recent_archive(self) -> list[str]:
        return list(self.redis.lrange("twin:archive", 0, 19))


def _dump(snapshot: dict) -> str:
    import json

    return json.dumps(snapshot)


class S3Archive:
    def __init__(self, client, bucket: str, region: str):
        self.client = client
        self.bucket = bucket
        self.region = region

    def ensure(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return
        except ClientError:
            logger.info("creating bucket %s", self.bucket)
        kwargs = {"Bucket": self.bucket}
        if self.region and self.region != "us-east-1":
            kwargs["CreateBucketConfiguration"] = {"LocationConstraint": self.region}
        self.client.create_bucket(**kwargs)

    def put_batch(self, readings: list[dict], alerts: list[dict]) -> str | None:
        if not readings:
            return None
        import json
        import uuid

        key = f"raw/{readings[-1]['timestamp']}-{uuid.uuid4().hex[:8]}.json"
        body = json.dumps({"readings": readings, "alerts": alerts}).encode()
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=body,
            ContentType="application/json",
        )
        return key
