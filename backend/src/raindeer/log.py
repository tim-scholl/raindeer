"""structlog setup: one JSON object per line on stdout, for the API and the worker."""

import logging
import sys

import structlog


def configure_logging(level: str = "INFO") -> None:
    """Route structlog and stdlib logging (uvicorn, alembic, procrastinate) through one
    JSON renderer, so every line on stdout is machine-readable."""
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)

    # uvicorn installs its own handlers and levels; let its records reach the root handler
    # and follow the root level instead.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.setLevel(logging.NOTSET)
        uvicorn_logger.propagate = True

    # Procrastinate's INFO lines contain each job's arguments (`call_string`); keep them out
    # of the logs (AGENTS rule 6). Failures still log arguments at ERROR, so job arguments
    # must be ids only (see raindeer.worker.tasks).
    logging.getLogger("procrastinate").setLevel(max(logging.WARNING, root.level))

    # httpcore2 logs full response headers at DEBUG (task 2.2 review). The Langfuse SDK logs
    # every span in full at DEBUG, prompt text included when content tracing is on (ADR-0014);
    # WARNING is its own default.
    logging.getLogger("httpcore2").setLevel(max(logging.INFO, root.level))
    logging.getLogger("langfuse").setLevel(max(logging.WARNING, root.level))
