import time
from collections import defaultdict
from datetime import datetime

from fastapi import Request
from prometheus_client import Counter, Gauge, Histogram

from app.core.logger import logging

HTTP_STATUS_COUNTS: defaultdict[int, int] = defaultdict(int)
REQUEST_COUNT = 0
START_TIME = datetime.now()

MEMORY_USAGE = Gauge("auth_memory_usage_bytes", "Memory usage in bytes")

CPU_USAGE = Gauge("auth_cpu_usage_percent", "CPU usage in percent")

LOGIN_COUNT = Counter("auth_login_count_total", "Total number of logins")

PAGE_LOAD_TIME = Histogram(
    "auth_page_load_time_seconds", "Page load time in seconds", buckets=(0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0, 7.5, 10.0)
)
REQUEST_COUNT_PROM = Counter("auth_http_requests_total", "Total number of HTTP requests", ["method", "endpoint"])

REQUEST_LATENCY = Histogram(
    "auth_http_request_duration_seconds",
    "Duration of HTTP requests",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

ERROR_COUNT = Counter("auth_http_errors_total", "Total number of HTTP errors", ["method", "endpoint"])


def _endpoint_label(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", "unmatched")


def get_version():
    try:
        with open("version.txt", "r") as f:
            for line in f:
                if line.startswith("auth-service="):
                    return line.strip().split("=")[1]
    except Exception as e:
        logging.error(f"Error when reading the version: {str(e)}")
        return "unknown"
    return "unknown"


SERVICE_VERSION = get_version()


def get_metrics_snapshot() -> dict:
    return {
        "version": SERVICE_VERSION,
        "requests_processed": REQUEST_COUNT,
        "http_status_codes": dict(HTTP_STATUS_COUNTS),
        "start_time": START_TIME.isoformat(),
        "uptime_seconds": (datetime.now() - START_TIME).total_seconds(),
    }


def update_resource_metrics():
    import psutil

    process = psutil.Process()
    MEMORY_USAGE.set(process.memory_info().rss)
    CPU_USAGE.set(psutil.cpu_percent(interval=None))


async def metrics_middleware(request: Request, call_next):
    global REQUEST_COUNT
    REQUEST_COUNT += 1

    update_resource_metrics()

    start_time = time.time()
    try:
        response = await call_next(request)
    except Exception:
        ERROR_COUNT.labels(request.method, _endpoint_label(request)).inc()
        raise
    response_time = time.time() - start_time
    endpoint = _endpoint_label(request)

    HTTP_STATUS_COUNTS[response.status_code] += 1
    REQUEST_COUNT_PROM.labels(request.method, endpoint).inc()
    REQUEST_LATENCY.labels(request.method, endpoint).observe(response_time)
    if response.status_code >= 400:
        ERROR_COUNT.labels(request.method, endpoint).inc()

    if endpoint.endswith(".html") or endpoint == "/" or endpoint.endswith("/profile") or endpoint.endswith("/login"):
        PAGE_LOAD_TIME.observe(response_time)
        logging.info(f"Page load time for {endpoint}: {response_time:.4f}s")

    return response
