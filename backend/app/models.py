"""Pydantic data models for extraction, verification, routing, and API payloads."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class ExtractedLineItem(BaseModel):
    description: str = Field(description="Line item description (品名・摘要)")
    quantity: Optional[int] = Field(
        default=None, description="Integer quantity (数量), or null if blank / lump sum"
    )
    unit: str = Field(default="式", description="Unit label (単位), e.g. 個, 箱, 式, 時間")
    unit_price: Optional[int] = Field(
        default=None, description="Integer unit price in JPY (単価), or null if blank"
    )
    tax_rate_percent: Optional[int] = Field(
        default=None,
        description="Tax rate percent for this line (8 or 10). Populate from row or invoice tax summary.",
    )
    amount: int = Field(
        description="Integer amount in JPY (金額). MUST be negative if marked with △, ▲, or - (discount/rebate)."
    )
    raw_amount_text: Optional[str] = Field(
        default=None,
        description="Exact amount string as printed on the invoice, e.g. '△ 30,000' or '¥147,000'",
    )


class ExtractedInvoice(BaseModel):
    supplier_name: str = Field(description="Supplier/issuer company name (NOT the recipient 株式会社サンプル商事)")
    supplier_registration_no: Optional[str] = Field(
        default=None,
        description="Japanese Qualified Invoice registration number (登録番号), e.g. T1010001000101",
    )
    invoice_number: str = Field(description="Invoice number (請求書番号)")
    raw_issue_date: str = Field(
        description="Issue date (発行日) verbatim as printed, e.g. '令和8年2月5日' or '2026/01/18'"
    )
    issue_date_iso: Optional[str] = Field(
        default=None, description="Issue date converted to YYYY-MM-DD"
    )
    raw_due_date: str = Field(
        description="Payment due date (お支払期日) verbatim as printed"
    )
    due_date_iso: Optional[str] = Field(
        default=None, description="Payment due date converted to YYYY-MM-DD"
    )
    currency: str = Field(default="JPY", description="Currency code, typically JPY")
    default_tax_rate_percent: Optional[int] = Field(
        default=10, description="Default consumption tax rate (8 or 10) when not specified per line"
    )
    lines: list[ExtractedLineItem] = Field(description="All invoice line items across all pages")
    subtotal: int = Field(description="Printed subtotal before tax (小計) in JPY")
    tax_amount: int = Field(description="Printed total consumption tax (消費税合計) in JPY")
    total_amount: int = Field(description="Printed grand total including tax (合計 / 御請求金額) in JPY")
    bank_details: Optional[str] = Field(
        default=None, description="Bank transfer details (お振込先) as printed"
    )
    handwritten_notes: list[str] = Field(
        default_factory=list,
        description="Any handwritten text, pen cross-outs, or manual edits visible anywhere on the invoice",
    )
    has_handwritten_bank_change: bool = Field(
        default=False,
        description="True if bank account / transfer details were crossed out or edited by hand",
    )
    has_handwritten_amount_change: bool = Field(
        default=False,
        description="True if any line amount, subtotal, tax, total, or date was altered by hand",
    )
    stamps: list[str] = Field(
        default_factory=list,
        description="Office stamps visible on the invoice (e.g. 受領 1/20 経理, 至急)",
    )
    scan_quality: Literal["clear", "fair", "poor"] = Field(
        default="clear",
        description="Visual legibility of the document ('poor' if blurry, cut off, or hard to read)",
    )
    extraction_confidence: float = Field(
        default=0.95,
        ge=0.0,
        le=1.0,
        description="Model self-assessed confidence (0.0-1.0) in the accuracy of all extracted fields",
    )
    extraction_notes: list[str] = Field(
        default_factory=list,
        description="Any ambiguities, partial occlusions, or noteworthy observations",
    )


class AccountingLineItem(BaseModel):
    description: str
    quantity: Optional[int] = None
    unit: str
    unit_price: Optional[int] = None
    amount: int
    tax_code: str


class AccountingInvoicePayload(BaseModel):
    partner_code: str
    invoice_number: str
    issue_date: str
    due_date: str
    currency: str = "JPY"
    lines: list[AccountingLineItem]
    subtotal: int
    tax_amount: int
    total_amount: int


class VerificationCheck(BaseModel):
    name: str
    status: Literal["pass", "warn", "fail"]
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class PartnerMatch(BaseModel):
    matched: bool
    partner_code: Optional[str] = None
    partner_name: Optional[str] = None
    match_method: Optional[Literal["registration_no", "exact_name", "alias", "unmatched"]] = "unmatched"
    extracted_name: str = ""
    extracted_registration_no: Optional[str] = None


class VerificationResult(BaseModel):
    passed_all_hard_checks: bool
    has_risk_warnings: bool
    is_duplicate: bool
    duplicate_of: Optional[str] = None
    partner_match: PartnerMatch
    normalized_payload: Optional[AccountingInvoicePayload] = None
    checks: list[VerificationCheck] = Field(default_factory=list)
    routing_reasons: list[str] = Field(default_factory=list)


class ExtractionMetrics(BaseModel):
    model: str
    attempts: int = 1
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    estimated_cost_usd: float = 0.0


class InvoiceStatus(str, Enum):
    AUTO_REGISTERED = "AUTO_REGISTERED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    DUPLICATE_BLOCKED = "DUPLICATE_BLOCKED"
    APPROVED_AND_REGISTERED = "APPROVED_AND_REGISTERED"
    REJECTED = "REJECTED"
    ERROR = "ERROR"


class InvoiceRecord(BaseModel):
    id: str
    filename: str
    file_path: str
    file_type: str
    page_count: int = 1
    has_text_layer: bool = False
    preview_urls: list[str] = Field(default_factory=list)
    status: InvoiceStatus
    accounting_id: Optional[str] = None
    api_error: Optional[dict[str, Any]] = None
    extracted: Optional[ExtractedInvoice] = None
    verification: Optional[VerificationResult] = None
    metrics: Optional[ExtractionMetrics] = None
    review_note: Optional[str] = None
    processed_at: str
