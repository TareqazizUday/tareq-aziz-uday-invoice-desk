"""End-to-end invoice intake orchestration: ingest -> extract -> verify -> route -> register."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.accounting_client import AccountingApiClient
from app.config import Settings
from app.extractor import OpenAIInvoiceExtractor
from app.ingest import ingest_file
from app.models import (
    AccountingInvoicePayload,
    ExtractionMetrics,
    InvoiceRecord,
    InvoiceStatus,
)
from app.store import InvoiceStore
from app.verifier import verify_invoice


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class InvoicePipeline:
    def __init__(
        self,
        settings: Settings,
        api_client: AccountingApiClient,
        store: InvoiceStore,
        extractor: Optional[OpenAIInvoiceExtractor] = None,
    ) -> None:
        self.settings = settings
        self.api_client = api_client
        self.store = store
        self._extractor = extractor
        self.settings.ensure_dirs()

    def _get_extractor(self) -> OpenAIInvoiceExtractor:
        if self._extractor is None:
            self._extractor = OpenAIInvoiceExtractor(self.settings)
        return self._extractor

    def process_file(self, file_path: Path) -> InvoiceRecord:
        """Process a single invoice end-to-end with 1-retry math self-correction."""
        record_id = file_path.stem
        doc = ingest_file(file_path, self.settings.preview_dir)
        preview_urls = [f"/previews/{p.name}" for p in doc.page_image_paths]

        partners = self.api_client.get_partners()
        tax_codes = self.api_client.get_tax_codes()
        existing_invoices = self.api_client.get_invoices()

        extractor = self._get_extractor()
        extracted, metrics = extractor.extract(doc)
        verification = verify_invoice(extracted, partners, tax_codes, existing_invoices)

        # Self-correction retry (max 1) ONLY if line math or totals failed (possible OCR misread)
        math_failed = any(
            c.name in {"line_item_math", "totals_recalculation"} and c.status == "fail"
            for c in verification.checks
        )
        if math_failed:
            feedback_lines = [
                f"- {c.name}: {c.message}"
                for c in verification.checks
                if c.status == "fail" and c.name in {"line_item_math", "totals_recalculation"}
            ]
            extracted_retry, retry_metrics = extractor.extract(
                doc, retry_feedback="\n".join(feedback_lines)
            )
            metrics = ExtractionMetrics(
                model=metrics.model,
                attempts=2,
                input_tokens=metrics.input_tokens + retry_metrics.input_tokens,
                output_tokens=metrics.output_tokens + retry_metrics.output_tokens,
                latency_ms=metrics.latency_ms + retry_metrics.latency_ms,
                estimated_cost_usd=round(
                    metrics.estimated_cost_usd + retry_metrics.estimated_cost_usd, 6
                ),
            )
            extracted = extracted_retry
            verification = verify_invoice(extracted, partners, tax_codes, existing_invoices)

        accounting_id: Optional[str] = None
        api_error: Optional[dict] = None

        # Routing Policy:
        # 1. Duplicate -> DUPLICATE_BLOCKED (never double-post)
        # 2. Hard failure OR any risk warning (handwriting/bank change/low confidence) -> NEEDS_REVIEW
        # 3. Clean pass -> AUTO_REGISTERED via POST /invoices
        if verification.is_duplicate:
            status = InvoiceStatus.DUPLICATE_BLOCKED
        elif not verification.passed_all_hard_checks or verification.has_risk_warnings:
            status = InvoiceStatus.NEEDS_REVIEW
        elif verification.normalized_payload is not None:
            api_res = self.api_client.register_invoice(verification.normalized_payload)
            if api_res.ok and api_res.data:
                status = InvoiceStatus.AUTO_REGISTERED
                accounting_id = api_res.data.get("accounting_id")
            elif api_res.error and api_res.error.get("code") == "DUPLICATE_INVOICE":
                status = InvoiceStatus.DUPLICATE_BLOCKED
                api_error = api_res.error
            else:
                status = InvoiceStatus.NEEDS_REVIEW
                api_error = api_res.error
                verification.routing_reasons.append(
                    f"Accounting API rejected payload: {(api_res.error or {}).get('code', 'ERROR')}"
                )
        else:
            status = InvoiceStatus.NEEDS_REVIEW

        record = InvoiceRecord(
            id=record_id,
            filename=doc.filename,
            file_path=str(file_path),
            file_type=doc.file_type,
            page_count=doc.page_count,
            has_text_layer=doc.has_text_layer,
            preview_urls=preview_urls,
            status=status,
            accounting_id=accounting_id,
            api_error=api_error,
            extracted=extracted,
            verification=verification,
            metrics=metrics,
            processed_at=_utc_now(),
        )
        self.store.upsert(record)
        return record

    def process_directory(self, folder: Optional[Path] = None) -> list[InvoiceRecord]:
        target = folder or self.settings.invoices_dir
        if not target.is_dir():
            raise FileNotFoundError(f"Sample invoices folder not found: {target}")
        supported = {".pdf", ".jpg", ".jpeg", ".png"}
        files = sorted(
            [p for p in target.iterdir() if p.is_file() and p.suffix.lower() in supported],
            key=lambda p: p.name,
        )
        if not files:
            raise FileNotFoundError(f"No PDF/JPG sample invoices found in: {target}")
        results: list[InvoiceRecord] = []
        for path in files:
            try:
                results.append(self.process_file(path))
            except Exception as exc:
                err_record = InvoiceRecord(
                    id=path.stem,
                    filename=path.name,
                    file_path=str(path),
                    file_type=path.suffix.lstrip(".").lower(),
                    status=InvoiceStatus.ERROR,
                    api_error={"code": "PIPELINE_ERROR", "message": str(exc)},
                    processed_at=_utc_now(),
                )
                self.store.upsert(err_record)
                results.append(err_record)
        return results

    def approve_and_register(
        self,
        record_id: str,
        payload: AccountingInvoicePayload,
        review_note: Optional[str] = None,
    ) -> InvoiceRecord:
        """Human-in-the-loop approval: register corrected/verified payload to the accounting API."""
        record = self.store.get(record_id)
        if not record:
            raise KeyError(f"Invoice record '{record_id}' not found")

        api_res = self.api_client.register_invoice(payload)
        if api_res.ok and api_res.data:
            record.status = InvoiceStatus.APPROVED_AND_REGISTERED
            record.accounting_id = api_res.data.get("accounting_id")
            record.api_error = None
            if record.verification:
                record.verification.normalized_payload = payload
            record.review_note = review_note or "Approved by human reviewer"
        else:
            record.api_error = api_res.error
            if api_res.error and api_res.error.get("code") == "DUPLICATE_INVOICE":
                record.status = InvoiceStatus.DUPLICATE_BLOCKED
            record.review_note = review_note
        record.processed_at = _utc_now()
        self.store.upsert(record)
        return record

    def reject_record(self, record_id: str, review_note: str = "") -> InvoiceRecord:
        record = self.store.get(record_id)
        if not record:
            raise KeyError(f"Invoice record '{record_id}' not found")
        record.status = InvoiceStatus.REJECTED
        record.review_note = review_note or "Rejected by human reviewer"
        record.processed_at = _utc_now()
        self.store.upsert(record)
        return record
