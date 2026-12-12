"""HTTP client for the existing Mock Accounting System API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.models import AccountingInvoicePayload


@dataclass
class ApiResult:
    ok: bool
    status_code: int
    data: Optional[dict[str, Any]] = None
    error: Optional[dict[str, Any]] = None


class AccountingApiClient:
    def __init__(self, base_url: str, api_key: str, timeout: float = 10.0) -> None:
        # Use 127.0.0.1 instead of localhost to avoid IPv6 ::1 fallback delays on Windows
        normalized = base_url.rstrip("/").replace("://localhost:", "://127.0.0.1:")
        self.base_url = normalized
        self.api_key = api_key
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "X-API-Key": self.api_key,
            "Content-Type": "application/json",
            "Connection": "close",
        }

    def health(self) -> ApiResult:
        try:
            with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
                resp = client.get("/health", headers={"Connection": "close"})
                body = resp.json()
                return ApiResult(
                    ok=resp.status_code == 200 and body.get("success", False),
                    status_code=resp.status_code,
                    data=body.get("data"),
                    error=body.get("error"),
                )
        except Exception as exc:
            return ApiResult(
                ok=False,
                status_code=0,
                error={"code": "CONNECTION_ERROR", "message": str(exc)},
            )

    def get_partners(self) -> list[dict[str, Any]]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            resp = client.get("/partners", headers=self._headers())
            resp.raise_for_status()
            body = resp.json()
            return body["data"]["partners"]

    def get_tax_codes(self) -> list[dict[str, Any]]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            resp = client.get("/tax-codes", headers=self._headers())
            resp.raise_for_status()
            body = resp.json()
            return body["data"]["tax_codes"]

    def get_invoices(self) -> list[dict[str, Any]]:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            resp = client.get("/invoices", headers=self._headers())
            resp.raise_for_status()
            body = resp.json()
            return body["data"]["invoices"]

    def register_invoice(self, payload: AccountingInvoicePayload) -> ApiResult:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            resp = client.post(
                "/invoices",
                headers=self._headers(),
                json=payload.model_dump(),
            )
            body = resp.json()
            return ApiResult(
                ok=resp.status_code == 201 and body.get("success", False),
                status_code=resp.status_code,
                data=body.get("data"),
                error=body.get("error"),
            )

    def delete_all_invoices(self) -> ApiResult:
        with httpx.Client(base_url=self.base_url, timeout=self.timeout) as client:
            resp = client.delete("/invoices", headers=self._headers())
            body = resp.json()
            return ApiResult(
                ok=resp.status_code == 200 and body.get("success", False),
                status_code=resp.status_code,
                data=body.get("data"),
                error=body.get("error"),
            )
