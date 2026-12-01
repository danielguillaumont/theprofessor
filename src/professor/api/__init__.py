"""HTTP API for the Heist Board. Serves local requests only; makes no outbound calls."""

from professor.api.app import create_app

__all__ = ["create_app"]
