"""Multimodal Japanese invoice extraction using OpenAI GPT-4o Vision."""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Optional

from openai import OpenAI

from app.config import Settings
from app.ingest import IngestedDocument
from app.models import ExtractedInvoice, ExtractionMetrics

SYSTEM_PROMPT = """You are a meticulous Japanese accounting document extraction engine.
You receive one or more page images of a Japanese supplier invoice (請求書 / 御請求書) addressed to 株式会社サンプル商事.

Extract ALL fields accurately into the required JSON schema. Follow these rules strictly:
1. Supplier vs. Recipient:
   - Extract the ISSUER / SUPPLIER company name (NOT the recipient "株式会社サンプル商事 経理部 御中").
   - Extract the supplier's 登録番号 (Qualified Invoice registration number, e.g. T1010001000101) if printed.
2. Dates:
   - Copy `raw_issue_date` (発行日) and `raw_due_date` (お支払期日) VERBATIM as printed (including Japanese era dates like 令和8年2月5日).
   - Ignore office received stamps (e.g. 受領 1/20 経理) — those are NOT the issue date.
   - Convert to `YYYY-MM-DD` in `issue_date_iso` / `due_date_iso` (Note: 令和1年 = 2019, so 令和8年 = 2026).
3. Line items (across ALL pages):
   - Extract EVERY single line item in order across all pages. Never truncate or summarize long tables.
   - If quantity (数量) or unit_price (単価) is blank (e.g. lump-sum 式), set them to null.
   - `unit` (単位) must be a non-empty string as printed (e.g. 個, 箱, 式, 時間, 本, 袋, 件).
   - IMPORTANT: In Japanese accounting, amounts prefixed with △, ▲, or - (such as 値引き △ 30,000) are NEGATIVE discounts/credits. Output `amount` as a NEGATIVE integer (e.g. -30000) and put the exact printed text in `raw_amount_text`.
   - Populate `tax_rate_percent` (8 or 10) for every line item. If there is a per-row 税率 column, use it; otherwise use the invoice's tax rate from the 消費税 summary.
4. Totals:
   - Extract integer JPY values (no currency symbols, no commas, no decimals) for `subtotal` (小計), `tax_amount` (sum of all 消費税 rows if split into 10% and 8%), and `total_amount` (合計 / 御請求金額).
5. Risk, Handwriting, and Scan Quality Detection (CRITICAL):
   - Inspect the entire page carefully for ANY handwritten pen annotations, cross-outs, margin notes, or alterations.
   - Record every handwritten note verbatim in `handwritten_notes`.
   - Set `has_handwritten_bank_change = true` if the bank transfer details (お振込先) are crossed out, modified, or annotated by hand.
   - Set `has_handwritten_amount_change = true` if any number, line amount, subtotal, tax, total, or date is altered by hand.
   - Record visible office stamps (e.g. 受領 1/20 経理, 至急) in `stamps`.
   - Set `scan_quality` to "poor" if the document is blurry, skewed badly, faint, cut off, or difficult to read with certainty, and lower `extraction_confidence` accordingly (< 0.80).
"""


def _image_data_url(path: Path) -> str:
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


class OpenAIInvoiceExtractor:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        if not settings.openai_api_key or settings.openai_api_key.startswith("your-"):
            raise RuntimeError(
                "OPENAI_API_KEY is not configured. Copy .env.example to .env and set your OpenAI API key."
            )
        self.client = OpenAI(api_key=settings.openai_api_key)

    def _estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return round(
            (input_tokens / 1_000_000) * self.settings.input_cost_per_million
            + (output_tokens / 1_000_000) * self.settings.output_cost_per_million,
            6,
        )

    def extract(
        self,
        doc: IngestedDocument,
        retry_feedback: Optional[str] = None,
    ) -> tuple[ExtractedInvoice, ExtractionMetrics]:
        """Extract structured invoice data from rendered page images (+ embedded text cross-check)."""
        prompt_parts = [
            f"Extract the invoice from file `{doc.filename}` ({doc.page_count} page(s))."
        ]
        if doc.has_text_layer and doc.embedded_text:
            prompt_parts.append(
                "Embedded PDF text layer is provided below as an auxiliary reference "
                "(still inspect the images carefully for stamps, handwriting, layout, and symbols like △):\n"
                f"```text\n{doc.embedded_text}\n```"
            )
        if retry_feedback:
            prompt_parts.append(
                "PREVIOUS EXTRACTION FAILED DETERMINISTIC VERIFICATION. "
                "Re-examine the invoice carefully and fix any OCR/transcription mistake:\n"
                f"{retry_feedback}"
            )

        user_content: list[dict] = [{"type": "text", "text": "\n\n".join(prompt_parts)}]
        for img_path in doc.page_image_paths:
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": _image_data_url(img_path), "detail": "high"},
                }
            )

        started = time.perf_counter()
        completion = self.client.beta.chat.completions.parse(
            model=self.settings.openai_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            response_format=ExtractedInvoice,
            temperature=0,
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        message = completion.choices[0].message
        if message.refusal:
            raise RuntimeError(f"OpenAI refused extraction: {message.refusal}")
        if message.parsed is None:
            raise RuntimeError("OpenAI returned empty structured invoice payload")

        usage = completion.usage
        input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)

        metrics = ExtractionMetrics(
            model=self.settings.openai_model,
            attempts=1,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=elapsed_ms,
            estimated_cost_usd=self._estimate_cost(input_tokens, output_tokens),
        )
        return message.parsed, metrics
