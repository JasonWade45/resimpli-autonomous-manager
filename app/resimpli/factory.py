"""Client selection: isolated test data by default until endpoints are verified."""
from __future__ import annotations

from typing import Any

from app.config import Settings
from app.logging_config import get_logger
from app.resimpli.client import ResimpliAPIClient
from app.resimpli.mock_client import MockResimpliClient
from app.resimpli.registry import build_registry

logger = get_logger("resimpli.factory")

Client = ResimpliAPIClient | MockResimpliClient


def build_client(settings: Settings) -> Client:
    if settings.resimpli_use_mock:
        logger.warning("Using ISOLATED TEST DATA source; no live REsimpli connection")
        return MockResimpliClient()
    logger.info("Using REsimpli API client with verified endpoint registry")
    return ResimpliAPIClient(settings, build_registry(settings))


def connection_status(client: Client) -> dict[str, Any]:
    status = client.auth_check()
    status["description"] = client.describe()
    return status
