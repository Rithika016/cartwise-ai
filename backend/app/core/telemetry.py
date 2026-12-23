from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

REQUEST_COUNT = Counter(
    "cartwise_http_requests_total",
    "Total HTTP requests",
    ["method", "path", "status"],
)

REQUEST_LATENCY = Histogram(
    "cartwise_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
)

SEARCH_LATENCY = Histogram(
    "cartwise_search_duration_seconds",
    "Product search latency in seconds",
    ["mode"],
)

RAG_LATENCY = Histogram(
    "cartwise_rag_duration_seconds",
    "RAG pipeline latency in seconds",
)

AGENT_RUNS = Counter(
    "cartwise_agent_runs_total",
    "Total agent orchestration runs",
    ["intent", "status"],
)


def init_telemetry(service_name: str = "cartwise-ai") -> trace.Tracer:
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)
