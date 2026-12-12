"""Deterministic verification and routing policy engine.

Design principle: The LLM handles perception/extraction only. Every financial calculation,
Japanese era date conversion, partner master lookup, duplicate guard, and risk gate is
enforced deterministically in pure Python.
"""

from __future__ import annotations

import math
import re
import unicodedata
from datetime import date
from typing import Any, Optional

from app.models import (
    AccountingInvoicePayload,
    AccountingLineItem,
    ExtractedInvoice,
    PartnerMatch,
    VerificationCheck,
    VerificationResult,
)

ERA_OFFSETS = {
    "令和": 2018,  # 令和1年 = 2019, 令和8年 = 2026
    "平成": 1988,
    "昭和": 1925,
    "大正": 1911,
}

WAREKI_RE = re.compile(r"(令和|平成|昭和|大正)\s*(元|\d{1,2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
JP_GREGORIAN_RE = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
SLASH_OR_DASH_RE = re.compile(r"(\d{4})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{1,2})")
NEGATIVE_MARKERS = ("△", "▲", "-", "−", "‐")


def normalize_text(value: str) -> str:
    """Normalize full-width Japanese characters and collapse whitespace."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value or "")).strip()


def normalize_registration_no(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", unicodedata.normalize("NFKC", value)).upper()
    return cleaned or None


def parse_japanese_date(raw: str, fallback_iso: Optional[str] = None) -> Optional[str]:
    """Deterministically convert Japanese Wareki or Gregorian date strings to YYYY-MM-DD."""
    normalized = unicodedata.normalize("NFKC", raw or "").strip()

    m = WAREKI_RE.search(normalized)
    if m:
        era, yr_str, month_str, day_str = m.groups()
        yr_num = 1 if yr_str == "元" else int(yr_str)
        year = ERA_OFFSETS[era] + yr_num
        return _validate_iso(year, int(month_str), int(day_str))

    m = JP_GREGORIAN_RE.search(normalized)
    if m:
        y, mo, d = map(int, m.groups())
        return _validate_iso(y, mo, d)

    m = SLASH_OR_DASH_RE.search(normalized)
    if m:
        y, mo, d = map(int, m.groups())
        return _validate_iso(y, mo, d)

    if fallback_iso:
        m = SLASH_OR_DASH_RE.fullmatch(unicodedata.normalize("NFKC", fallback_iso).strip())
        if m:
            y, mo, d = map(int, m.groups())
            return _validate_iso(y, mo, d)
    return None


def _validate_iso(year: int, month: int, day: int) -> Optional[str]:
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def resolve_partner(
    supplier_name: str,
    registration_no: Optional[str],
    partners: list[dict[str, Any]],
) -> PartnerMatch:
    """Match invoice supplier against the live partner master without fuzzy hallucination.

    Priority:
      1. Exact Japanese Qualified Invoice registration_no (T-number)
      2. Exact normalized official name
      3. Exact normalized alias
    """
    norm_reg = normalize_registration_no(registration_no)
    norm_name = normalize_text(supplier_name)

    if norm_reg:
        for p in partners:
            if normalize_registration_no(p.get("registration_no")) == norm_reg:
                return PartnerMatch(
                    matched=True,
                    partner_code=p["partner_code"],
                    partner_name=p["name"],
                    match_method="registration_no",
                    extracted_name=supplier_name,
                    extracted_registration_no=norm_reg,
                )

    if norm_name:
        for p in partners:
            if normalize_text(p.get("name", "")) == norm_name:
                return PartnerMatch(
                    matched=True,
                    partner_code=p["partner_code"],
                    partner_name=p["name"],
                    match_method="exact_name",
                    extracted_name=supplier_name,
                    extracted_registration_no=norm_reg,
                )
        for p in partners:
            for alias in p.get("aliases", []):
                if normalize_text(alias) == norm_name:
                    return PartnerMatch(
                        matched=True,
                        partner_code=p["partner_code"],
                        partner_name=p["name"],
                        match_method="alias",
                        extracted_name=supplier_name,
                        extracted_registration_no=norm_reg,
                    )

    return PartnerMatch(
        matched=False,
        partner_code=None,
        partner_name=None,
        match_method="unmatched",
        extracted_name=supplier_name,
        extracted_registration_no=norm_reg,
    )


def verify_invoice(
    extracted: ExtractedInvoice,
    partners: list[dict[str, Any]],
    tax_codes: list[dict[str, Any]],
    existing_invoices: list[dict[str, Any]],
    confidence_threshold: float = 0.85,
) -> VerificationResult:
    """Run all deterministic checks and construct the accounting payload when valid."""
    checks: list[VerificationCheck] = []
    routing_reasons: list[str] = []

    # Build tax rate lookup from live /tax-codes (e.g. {10: ("T10", 0.10), 8: ("T08", 0.08)})
    rate_to_code: dict[int, tuple[str, float]] = {}
    code_to_rate: dict[str, float] = {}
    for tc in tax_codes:
        pct = int(round(float(tc["rate"]) * 100))
        rate_to_code[pct] = (tc["tax_code"], float(tc["rate"]))
        code_to_rate[tc["tax_code"]] = float(tc["rate"])

    # 1. Partner master resolution
    partner_match = resolve_partner(
        extracted.supplier_name, extracted.supplier_registration_no, partners
    )
    if partner_match.matched:
        checks.append(
            VerificationCheck(
                name="partner_match",
                status="pass",
                message=f"Matched {partner_match.partner_code} ({partner_match.partner_name}) via {partner_match.match_method}",
                details=partner_match.model_dump(),
            )
        )
    else:
        msg = (
            f"Supplier '{extracted.supplier_name}' (reg: {extracted.supplier_registration_no or 'N/A'}) "
            "not found in accounting partner master (PARTNER_NOT_FOUND)."
        )
        checks.append(
            VerificationCheck(
                name="partner_match",
                status="fail",
                message=msg,
                details=partner_match.model_dump(),
            )
        )
        routing_reasons.append("Unregistered supplier — requires partner master registration")

    # 2. Deterministic date parsing (Wareki + Gregorian) & chronology
    issue_iso = parse_japanese_date(extracted.raw_issue_date, extracted.issue_date_iso)
    due_iso = parse_japanese_date(extracted.raw_due_date, extracted.due_date_iso)
    if not issue_iso or not due_iso:
        checks.append(
            VerificationCheck(
                name="date_validation",
                status="fail",
                message="Could not parse valid YYYY-MM-DD dates from invoice.",
                details={
                    "raw_issue_date": extracted.raw_issue_date,
                    "parsed_issue": issue_iso,
                    "raw_due_date": extracted.raw_due_date,
                    "parsed_due": due_iso,
                },
            )
        )
        routing_reasons.append("Invalid or unparseable invoice dates")
    elif date.fromisoformat(due_iso) < date.fromisoformat(issue_iso):
        checks.append(
            VerificationCheck(
                name="date_validation",
                status="fail",
                message=f"Due date ({due_iso}) is earlier than issue date ({issue_iso}).",
                details={"issue_date": issue_iso, "due_date": due_iso},
            )
        )
        routing_reasons.append("Due date precedes issue date")
    else:
        corrected = (
            (extracted.issue_date_iso and extracted.issue_date_iso != issue_iso)
            or (extracted.due_date_iso and extracted.due_date_iso != due_iso)
        )
        note = " (corrected LLM era-date conversion)" if corrected else ""
        checks.append(
            VerificationCheck(
                name="date_validation",
                status="pass",
                message=f"Valid dates: issue {issue_iso}, due {due_iso}{note}",
                details={
                    "raw_issue_date": extracted.raw_issue_date,
                    "issue_date": issue_iso,
                    "raw_due_date": extracted.raw_due_date,
                    "due_date": due_iso,
                    "llm_iso_corrected": bool(corrected),
                },
            )
        )

    # 3. Line-item normalization, negative-triangle sign guard, and line math
    accounting_lines: list[AccountingLineItem] = []
    line_errors: list[str] = []
    sign_corrections: list[str] = []
    unknown_tax_rates: set[int] = set()

    if not extracted.lines:
        line_errors.append("No line items extracted.")

    for idx, item in enumerate(extracted.lines):
        amount = item.amount
        raw_amt = (item.raw_amount_text or "").strip()
        # Deterministic guard for Japanese discount triangle △ / ▲
        if amount > 0 and any(raw_amt.startswith(m) for m in NEGATIVE_MARKERS):
            amount = -abs(amount)
            sign_corrections.append(f"lines[{idx}] '{item.description}': corrected {raw_amt} -> {amount}")

        if item.quantity is not None and item.unit_price is not None:
            expected_line_amt = item.quantity * item.unit_price
            if expected_line_amt != amount:
                line_errors.append(
                    f"lines[{idx}] '{item.description}': {item.quantity} * {item.unit_price} = {expected_line_amt} != {amount}"
                )

        rate_pct = item.tax_rate_percent or extracted.default_tax_rate_percent or 10
        if rate_pct not in rate_to_code:
            unknown_tax_rates.add(rate_pct)
            tax_code = f"T{rate_pct:02d}"
        else:
            tax_code = rate_to_code[rate_pct][0]

        unit = (item.unit or "").strip() or "式"
        description = (item.description or "").strip()
        if not description:
            line_errors.append(f"lines[{idx}] has empty description.")

        accounting_lines.append(
            AccountingLineItem(
                description=description,
                quantity=item.quantity,
                unit=unit,
                unit_price=item.unit_price,
                amount=amount,
                tax_code=tax_code,
            )
        )

    if unknown_tax_rates:
        checks.append(
            VerificationCheck(
                name="tax_code_mapping",
                status="fail",
                message=f"Unsupported tax rate(s): {sorted(unknown_tax_rates)}%",
                details={"unknown_rates": sorted(unknown_tax_rates)},
            )
        )
        routing_reasons.append("Unknown tax rate on one or more line items")
    else:
        used_codes = sorted({line.tax_code for line in accounting_lines})
        checks.append(
            VerificationCheck(
                name="tax_code_mapping",
                status="pass",
                message=f"Mapped all {len(accounting_lines)} line(s) to valid tax codes: {', '.join(used_codes)}",
                details={"tax_codes": used_codes},
            )
        )

    if line_errors:
        checks.append(
            VerificationCheck(
                name="line_item_math",
                status="fail",
                message="; ".join(line_errors),
                details={"errors": line_errors},
            )
        )
        routing_reasons.append("Line-item arithmetic discrepancy")
    else:
        extra = f" ({len(sign_corrections)} negative discount sign(s) normalized)" if sign_corrections else ""
        checks.append(
            VerificationCheck(
                name="line_item_math",
                status="pass",
                message=f"All {len(accounting_lines)} line item(s) verified{extra}",
                details={"line_count": len(accounting_lines), "sign_corrections": sign_corrections},
            )
        )

    # 4. Subtotal, per-tax-code floor tax, and grand total verification
    expected_subtotal = sum(line.amount for line in accounting_lines)
    subtotal_by_code: dict[str, int] = {}
    for line in accounting_lines:
        subtotal_by_code[line.tax_code] = subtotal_by_code.get(line.tax_code, 0) + line.amount

    tax_by_code: dict[str, int] = {}
    for code, sub in subtotal_by_code.items():
        rate = code_to_rate.get(code, 0.0)
        tax_by_code[code] = math.floor(sub * rate)

    expected_tax = sum(tax_by_code.values())
    expected_total = expected_subtotal + expected_tax

    amount_mismatches: list[str] = []
    if extracted.subtotal != expected_subtotal:
        amount_mismatches.append(
            f"subtotal printed={extracted.subtotal:,} vs sum(lines)={expected_subtotal:,}"
        )
    if extracted.tax_amount != expected_tax:
        amount_mismatches.append(
            f"tax printed={extracted.tax_amount:,} vs recalculated={expected_tax:,}"
        )
    if extracted.total_amount != expected_total:
        amount_mismatches.append(
            f"total printed={extracted.total_amount:,} vs expected={expected_total:,}"
        )

    if amount_mismatches:
        checks.append(
            VerificationCheck(
                name="totals_recalculation",
                status="fail",
                message="Amount mismatch: " + "; ".join(amount_mismatches),
                details={
                    "printed": {
                        "subtotal": extracted.subtotal,
                        "tax_amount": extracted.tax_amount,
                        "total_amount": extracted.total_amount,
                    },
                    "recalculated": {
                        "subtotal": expected_subtotal,
                        "tax_amount": expected_tax,
                        "total_amount": expected_total,
                        "subtotal_by_code": subtotal_by_code,
                        "tax_by_code": tax_by_code,
                    },
                },
            )
        )
        routing_reasons.append("Subtotal, tax, or total mismatch against line items")
    else:
        checks.append(
            VerificationCheck(
                name="totals_recalculation",
                status="pass",
                message=f"Exact match: subtotal ¥{expected_subtotal:,} + tax ¥{expected_tax:,} = ¥{expected_total:,}",
                details={"subtotal_by_code": subtotal_by_code, "tax_by_code": tax_by_code},
            )
        )

    # 5. Duplicate & near-duplicate detection against existing accounting records
    is_duplicate = False
    duplicate_of: Optional[str] = None
    norm_inv_no = normalize_text(extracted.invoice_number)

    if partner_match.matched and norm_inv_no:
        for rec in existing_invoices:
            if (
                rec.get("partner_code") == partner_match.partner_code
                and normalize_text(rec.get("invoice_number", "")) == norm_inv_no
            ):
                is_duplicate = True
                duplicate_of = rec.get("accounting_id")
                break

    if is_duplicate:
        checks.append(
            VerificationCheck(
                name="duplicate_check",
                status="fail",
                message=(
                    f"Duplicate invoice: ({partner_match.partner_code}, {extracted.invoice_number}) "
                    f"already registered as {duplicate_of}."
                ),
                details={"duplicate_of": duplicate_of},
            )
        )
        routing_reasons.append(f"Duplicate of registered invoice {duplicate_of}")
    else:
        near_dup = None
        if partner_match.matched and issue_iso:
            for rec in existing_invoices:
                if (
                    rec.get("partner_code") == partner_match.partner_code
                    and rec.get("issue_date") == issue_iso
                    and rec.get("total_amount") == expected_total
                ):
                    near_dup = rec
                    break
        if near_dup:
            checks.append(
                VerificationCheck(
                    name="duplicate_check",
                    status="warn",
                    message=(
                        f"Potential near-duplicate of {near_dup.get('accounting_id')} "
                        f"({near_dup.get('invoice_number')}): same supplier, issue date, and total."
                    ),
                    details={"near_duplicate": near_dup},
                )
            )
            routing_reasons.append("Possible near-duplicate (same supplier, date, and amount)")
        else:
            checks.append(
                VerificationCheck(
                    name="duplicate_check",
                    status="pass",
                    message="No duplicate found in accounting system",
                )
            )

    # 6. Business-control & fraud risk check (handwriting / bank change / currency)
    risk_flags: list[str] = []
    if extracted.has_handwritten_bank_change:
        risk_flags.append(
            "Handwritten modification to bank transfer account detected (payment-fraud / BEC risk)"
        )
    if extracted.has_handwritten_amount_change:
        risk_flags.append("Handwritten alteration to invoice amount or date detected")
    if extracted.handwritten_notes and not (
        extracted.has_handwritten_bank_change or extracted.has_handwritten_amount_change
    ):
        risk_flags.append(f"Handwritten annotation detected: {'; '.join(extracted.handwritten_notes)}")
    if extracted.currency.upper() != "JPY":
        risk_flags.append(f"Non-JPY currency detected: {extracted.currency}")

    if risk_flags:
        checks.append(
            VerificationCheck(
                name="fraud_and_handwriting_check",
                status="warn",
                message="; ".join(risk_flags),
                details={
                    "handwritten_notes": extracted.handwritten_notes,
                    "has_handwritten_bank_change": extracted.has_handwritten_bank_change,
                    "has_handwritten_amount_change": extracted.has_handwritten_amount_change,
                    "stamps": extracted.stamps,
                },
            )
        )
        routing_reasons.extend(risk_flags)
    else:
        checks.append(
            VerificationCheck(
                name="fraud_and_handwriting_check",
                status="pass",
                message="No handwritten edits or bank-account anomalies detected",
                details={"stamps": extracted.stamps},
            )
        )

    # 7. Extraction confidence & scan legibility check
    if extracted.scan_quality == "poor" or extracted.extraction_confidence < confidence_threshold:
        msg = (
            f"Low confidence ({extracted.extraction_confidence:.0%}) or poor scan quality "
            f"({extracted.scan_quality}) — human verification required."
        )
        checks.append(
            VerificationCheck(
                name="confidence_and_quality",
                status="warn",
                message=msg,
                details={
                    "confidence": extracted.extraction_confidence,
                    "scan_quality": extracted.scan_quality,
                    "notes": extracted.extraction_notes,
                },
            )
        )
        routing_reasons.append("Low OCR confidence / poor scan quality")
    else:
        checks.append(
            VerificationCheck(
                name="confidence_and_quality",
                status="pass",
                message=f"High confidence ({extracted.extraction_confidence:.0%}), scan quality: {extracted.scan_quality}",
                details={
                    "confidence": extracted.extraction_confidence,
                    "scan_quality": extracted.scan_quality,
                },
            )
        )

    # Build normalized API payload if core required fields exist
    normalized_payload: Optional[AccountingInvoicePayload] = None
    if (
        partner_match.matched
        and partner_match.partner_code
        and issue_iso
        and due_iso
        and extracted.invoice_number
        and accounting_lines
    ):
        normalized_payload = AccountingInvoicePayload(
            partner_code=partner_match.partner_code,
            invoice_number=extracted.invoice_number.strip(),
            issue_date=issue_iso,
            due_date=due_iso,
            currency="JPY",
            lines=accounting_lines,
            subtotal=extracted.subtotal,
            tax_amount=extracted.tax_amount,
            total_amount=extracted.total_amount,
        )

    passed_all_hard_checks = all(c.status != "fail" for c in checks)
    has_risk_warnings = any(c.status == "warn" for c in checks)

    return VerificationResult(
        passed_all_hard_checks=passed_all_hard_checks,
        has_risk_warnings=has_risk_warnings,
        is_duplicate=is_duplicate,
        duplicate_of=duplicate_of,
        partner_match=partner_match,
        normalized_payload=normalized_payload,
        checks=checks,
        routing_reasons=routing_reasons,
    )
