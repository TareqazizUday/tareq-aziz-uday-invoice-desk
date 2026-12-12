"""FastAPI web server for the Invoice Intake Pipeline and Human Review Dashboard."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.accounting_client import AccountingApiClient
from app.config import get_settings
from app.models import AccountingInvoicePayload, InvoiceStatus
from app.pipeline import InvoicePipeline
from app.store import InvoiceStore

settings = get_settings()
settings.ensure_dirs()

api_client = AccountingApiClient(settings.accounting_api_url, settings.accounting_api_key)
store = InvoiceStore(settings.db_path)
pipeline = InvoicePipeline(settings=settings, api_client=api_client, store=store)

app = FastAPI(title="AI Invoice Intake Automation", version="1.0.0")
app.mount("/previews", StaticFiles(directory=str(settings.preview_dir)), name="previews")
app.mount("/css", StaticFiles(directory=str(settings.frontend_dir / "css")), name="css")
app.mount("/js", StaticFiles(directory=str(settings.frontend_dir / "js")), name="js")


class ApproveRequest(BaseModel):
    payload: AccountingInvoicePayload
    review_note: Optional[str] = None


class RejectRequest(BaseModel):
    review_note: str = ""


@app.get("/")
def serve_landing() -> FileResponse:
    return FileResponse(settings.frontend_dir / "index.html")


@app.get("/app")
def serve_queue() -> FileResponse:
    return FileResponse(settings.frontend_dir / "app.html")


@app.get("/app/review")
def serve_review() -> FileResponse:
    return FileResponse(settings.frontend_dir / "review.html")


@app.get("/api/status")
def get_system_status() -> dict:
    health = api_client.health()
    records = store.list_all()
    counts = {s.value: 0 for s in InvoiceStatus}
    total_cost = 0.0
    total_latency = 0
    metric_count = 0
    for rec in records:
        counts[rec.status.value] = counts.get(rec.status.value, 0) + 1
        if rec.metrics:
            total_cost += rec.metrics.estimated_cost_usd
            total_latency += rec.metrics.latency_ms
            metric_count += 1

    partners = api_client.get_partners() if health.ok else []
    tax_codes = api_client.get_tax_codes() if health.ok else []
    registered = api_client.get_invoices() if health.ok else []

    return {
        "accounting_api_ok": health.ok,
        "accounting_api_url": settings.accounting_api_url,
        "openai_model": settings.openai_model,
        "openai_configured": bool(
            settings.openai_api_key and not settings.openai_api_key.startswith("your-")
        ),
        "counts": counts,
        "total_processed": len(records),
        "registered_in_accounting": len(registered),
        "total_estimated_cost_usd": round(total_cost, 6),
        "avg_latency_ms": int(total_latency / metric_count) if metric_count else 0,
        "partners": partners,
        "tax_codes": tax_codes,
    }


@app.get("/api/invoices")
def list_records() -> dict:
    records = store.list_all()
    return {"records": [r.model_dump() for r in records]}


@app.get("/api/invoices/{record_id}")
def get_record(record_id: str) -> dict:
    record = store.get(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return {"record": record.model_dump()}


@app.get("/api/accounting-invoices")
def list_accounting_invoices() -> dict:
    return {"invoices": api_client.get_invoices()}


@app.post("/api/process-samples")
def process_samples() -> dict:
    if not api_client.health().ok:
        raise HTTPException(
            status_code=503,
            detail="Accounting API is unreachable on " + settings.accounting_api_url,
        )
    invoices_dir = settings.invoices_dir
    if not invoices_dir.is_dir():
        raise HTTPException(
            status_code=500,
            detail=f"Sample invoices folder not found: {invoices_dir}",
        )
    try:
        records = pipeline.process_directory(invoices_dir)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Batch processing failed: {exc}") from exc
    return {
        "processed": len(records),
        "records": [r.model_dump() for r in records],
    }


@app.post("/api/upload")
async def upload_invoice(file: UploadFile = File(...)) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".pdf", ".jpg", ".jpeg", ".png"}:
        raise HTTPException(status_code=400, detail="Only PDF, JPG, and PNG files are supported")

    dest = settings.upload_dir / Path(file.filename).name
    content = await file.read()
    dest.write_bytes(content)

    try:
        record = pipeline.process_file(dest)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
    return {"record": record.model_dump()}


@app.post("/api/invoices/{record_id}/approve")
def approve_invoice(record_id: str, req: ApproveRequest) -> dict:
    try:
        updated = pipeline.approve_and_register(
            record_id=record_id,
            payload=req.payload,
            review_note=req.review_note,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Record not found")
    return {"record": updated.model_dump()}


@app.post("/api/invoices/{record_id}/reject")
def reject_invoice(record_id: str, req: RejectRequest) -> dict:
    try:
        updated = pipeline.reject_record(record_id=record_id, review_note=req.review_note)
    except KeyError:
        raise HTTPException(status_code=404, detail="Record not found")
    return {"record": updated.model_dump()}


@app.post("/api/reset")
def reset_all() -> dict:
    removed_local = store.clear()
    api_res = api_client.delete_all_invoices()
    return {
        "removed_local": removed_local,
        "removed_accounting": (api_res.data or {}).get("removed", 0) if api_res.ok else 0,
    }
