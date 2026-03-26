import logging
import os
from agent_framework.observability import configure_otel_providers
from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
    OTLPSpanExporter,
)
from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
    OTLPMetricExporter,
)
from opentelemetry.exporter.otlp.proto.http._log_exporter import (
    OTLPLogExporter,
)

def initiate_otel_configuration() -> None:
    """Configure OpenTelemetry exporters lazily.

    Azure Functions のワーカーは同梱依存関係(例: grpc)を優先することがあり、
    import 時に OTLP gRPC exporter を初期化すると互換性不一致でインデックスが失敗し得る。
    実行時に必要な場合のみ有効化する。
    """

    enable_console_exporters = os.environ.get("ENABLE_CONSOLE_EXPORTERS", "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if enable_console_exporters:
        configure_otel_providers(enable_sensitive_data=True)
        logging.info("Configured Console exporters for OpenTelemetry.")
    enable_otlp_exporters = os.environ.get("ENABLE_OTLP_EXPORTERS", "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    if enable_otlp_exporters:
        base_endpoint = "http://aspire:18890"
        traces_endpoint = f"{base_endpoint}/v1/traces"
        metrics_endpoint = f"{base_endpoint}/v1/metrics"
        logs_endpoint = f"{base_endpoint}/v1/logs"

        exporters = [
            OTLPSpanExporter(endpoint=traces_endpoint),
            OTLPMetricExporter(endpoint=metrics_endpoint),
            OTLPLogExporter(endpoint=logs_endpoint),
        ]

        configure_otel_providers(exporters=exporters, enable_sensitive_data=True)
        logging.info(
            "Configured OTLP HTTP exporters. "
            f"base={base_endpoint} traces={traces_endpoint} metrics={metrics_endpoint} logs={logs_endpoint}"
        )
        