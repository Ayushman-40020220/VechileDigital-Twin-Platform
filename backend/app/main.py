import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.runtime import Runtime, build_runtime
from app.agentic import router as agentic_router
from app.schemas import IngestRequest
from app.service import UnknownVehicle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)


def _http_unknown(exc: UnknownVehicle) -> HTTPException:
    return HTTPException(status_code=422, detail=str(exc))


def create_app(runtime: Runtime | None = None) -> FastAPI:
    runtime = runtime or build_runtime()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runtime = runtime
        runtime.bind_loop(asyncio.get_running_loop())
        await asyncio.to_thread(runtime.startup)
        task = asyncio.create_task(runtime.fanout())
        try:
            yield
        finally:
            runtime.shutdown()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="Vehicle Digital Twin",
        version="1.0.0",
        summary="Telemetry ingest, health monitoring, and live twin state.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/")
    def root():
        return {
            "service": "vehicle-digital-twin",
            "dashboard": "http://127.0.0.1:5173",
            "docs": "/docs",
        }

    @app.get("/health")
    def health():
        return runtime.health()

    @app.get("/api/vehicles")
    def vehicles():
        return {"vehicles": runtime.service.fleet()}

    @app.get("/api/vehicles/{vehicle_id}")
    def vehicle(vehicle_id: str):
        try:
            return runtime.service.vehicle(vehicle_id)
        except UnknownVehicle as exc:
            raise _http_unknown(exc) from exc

    @app.get("/api/vehicles/{vehicle_id}/history")
    def history(vehicle_id: str, limit: int = Query(default=120, ge=1, le=500)):
        try:
            return {"vehicle_id": vehicle_id, "readings": runtime.service.history(vehicle_id, limit)}
        except UnknownVehicle as exc:
            raise _http_unknown(exc) from exc

    @app.get("/api/alerts")
    def alerts(
        limit: int = Query(default=40, ge=1, le=200),
        vehicle_id: str | None = None,
    ):
        try:
            return {"alerts": runtime.service.alerts(limit, vehicle_id)}
        except UnknownVehicle as exc:
            raise _http_unknown(exc) from exc

    @app.get("/api/archive")
    def archive(limit: int = Query(default=8, ge=1, le=20)):
        return {"objects": runtime.cache.recent_archive()[:limit]}

    @app.post("/api/telemetry", status_code=202)
    def telemetry(body: IngestRequest):
        try:
            return runtime.ingest(body.readings)
        except UnknownVehicle as exc:
            raise _http_unknown(exc) from exc

    @app.websocket("/ws")
    async def live(socket: WebSocket):
        await socket.accept()
        runtime.sockets.add(socket)
        try:
            await socket.send_json({"type": "snapshot", "vehicles": runtime.service.fleet()})
            while True:
                await socket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            runtime.sockets.discard(socket)

    app.include_router(agentic_router)
    return app


app = create_app()
