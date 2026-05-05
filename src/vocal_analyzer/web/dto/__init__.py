"""Data-transfer-object models for the HTTP API boundary.

Modules under this package are the *contract* between the FastAPI handlers
and any caller (the dashboard SPA, curl scripts, future SDKs). Engine
dataclasses live in ``vocal_analyzer.engine`` and ``vocal_analyzer.models``
and intentionally do not cross this boundary directly — DTOs in this
package translate between them.
"""
