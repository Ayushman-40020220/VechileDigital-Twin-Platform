"""API Gateway entrypoint for the same ingest path the FastAPI service uses.

Set LIVE_FANOUT=false. Connected dashboard tasks subscribe to Redis and
forward the publish that this function makes after it stores the reading.
"""

import base64
import json

from app.runtime import build_runtime
from app.schemas import IngestRequest

_runtime = None


def _runtime_singleton():
    global _runtime
    if _runtime is None:
        _runtime = build_runtime()
        _runtime.startup()
    return _runtime


def handler(event, context):
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode()
    payload = json.loads(body)
    if "readings" not in payload:
        payload = {"readings": [payload]}
    model = IngestRequest.model_validate(payload)
    result = _runtime_singleton().ingest(model.readings)
    return {
        "statusCode": 202,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(result),
    }
