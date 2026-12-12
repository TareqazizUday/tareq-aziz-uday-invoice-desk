"""Single-command launcher for the Mock Accounting API + Invoice Intake Dashboard / CLI.

Usage:
    python run.py           # Starts Mock Accounting API (8080) + Web Review UI (8000)
    python run.py --batch   # Runs headless batch intake on backend/invoices/ and prints summary
    python run.py --reset   # Clears local SQLite + accounting API before batch run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import uvicorn

from app.accounting_client import AccountingApiClient
from app.config import get_settings
from app.pipeline import InvoicePipeline
from app.store import InvoiceStore


def ensure_accounting_api(api_client: AccountingApiClient) -> subprocess.Popen | None:
    """Start accounting_api.py as a managed child process if port 8080 is not already up."""
    if api_client.health().ok:
        print(f"[ok] Mock Accounting API already running at {api_client.base_url}")
        return None

    api_script = BACKEND_DIR / "accounting_api.py"
    if not api_script.exists():
        raise FileNotFoundError(f"Expected {api_script} to exist.")

    print("[start] Launching Mock Accounting API (backend/accounting_api.py) on http://localhost:8080 ...")
    proc = subprocess.Popen(
        [sys.executable, str(api_script)],
        cwd=str(BACKEND_DIR),
    )

    for _ in range(30):
        if api_client.health().ok:
            print("[ok] Mock Accounting API is healthy.")
            return proc
        time.sleep(0.25)

    proc.terminate()
    raise RuntimeError("Mock Accounting API failed to become healthy within 7.5 seconds.")


def run_batch(reset: bool = False) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    api_client = AccountingApiClient(settings.accounting_api_url, settings.accounting_api_key)
    proc = ensure_accounting_api(api_client)

    try:
        store = InvoiceStore(settings.db_path)
        if reset:
            store.clear()
            api_client.delete_all_invoices()

        pipeline = InvoicePipeline(settings=settings, api_client=api_client, store=store)
        records = pipeline.process_directory(settings.invoices_dir)

        print("\n" + "=" * 96)
        print(f"{'FILE':<18} {'STATUS':<22} {'PARTNER':<9} {'INVOICE NO':<15} {'TOTAL (JPY)':>12} {'NOTES'}")
        print("-" * 96)
        total_cost = 0.0
        total_ms = 0
        for r in records:
            pcode = (
                r.verification.partner_match.partner_code
                if r.verification and r.verification.partner_match.partner_code
                else "NONE"
            )
            inv_no = r.extracted.invoice_number if r.extracted else "-"
            total_amt = f"{r.extracted.total_amount:,}" if r.extracted else "-"
            if r.accounting_id:
                note = f"Registered as {r.accounting_id}"
            elif r.verification and r.verification.routing_reasons:
                note = "; ".join(r.verification.routing_reasons[:2])
            elif r.api_error:
                note = str(r.api_error.get("message", ""))
            else:
                note = ""
            print(f"{r.filename:<18} {r.status.value:<22} {pcode:<9} {inv_no:<15} {total_amt:>12}  {note}")
            if r.metrics:
                total_cost += r.metrics.estimated_cost_usd
                total_ms += r.metrics.latency_ms
        print("=" * 96)
        avg_ms = int(total_ms / len(records)) if records else 0
        print(
            f"Processed: {len(records)} | Est. Total Cost: ${total_cost:.5f} "
            f"| Avg Latency: {avg_ms} ms | Saved report: backend/data/batch_results.json"
        )

        out_path = settings.data_dir / "batch_results.json"
        payload = [r.model_dump() for r in records]
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # Commit-friendly evidence copy (backend/data is gitignored).
        demo_dir = BACKEND_DIR / "demo"
        demo_dir.mkdir(parents=True, exist_ok=True)
        summary = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "processed": len(records),
            "total_estimated_cost_usd": round(total_cost, 6),
            "avg_latency_ms": avg_ms,
            "results": [
                {
                    "filename": r.filename,
                    "status": r.status.value,
                    "partner_code": (
                        r.verification.partner_match.partner_code
                        if r.verification and r.verification.partner_match
                        else None
                    ),
                    "invoice_number": r.extracted.invoice_number if r.extracted else None,
                    "total_amount": r.extracted.total_amount if r.extracted else None,
                    "accounting_id": r.accounting_id,
                    "routing_reasons": (
                        list(r.verification.routing_reasons)
                        if r.verification and r.verification.routing_reasons
                        else []
                    ),
                    "estimated_cost_usd": (
                        r.metrics.estimated_cost_usd if r.metrics else None
                    ),
                    "latency_ms": r.metrics.latency_ms if r.metrics else None,
                }
                for r in records
            ],
        }
        (demo_dir / "batch_summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"| Also saved commit-friendly summary: backend/demo/batch_summary.json")
        return 0
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=5)


def run_server() -> int:
    settings = get_settings()
    settings.ensure_dirs()
    api_client = AccountingApiClient(settings.accounting_api_url, settings.accounting_api_key)
    proc = ensure_accounting_api(api_client)

    try:
        print(f"[start] Launching Invoice Intake Review Dashboard at http://localhost:{settings.app_port}")
        print("        Press Ctrl+C to stop both services.")
        uvicorn.run(
            "app.main:app",
            host="0.0.0.0",
            port=settings.app_port,
            log_level="info",
            app_dir=str(BACKEND_DIR),
        )
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        if proc is not None:
            print("[stop] Stopping Mock Accounting API ...")
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Invoice Intake Automation Launcher")
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Run headless batch processing on backend/invoices/ instead of launching the web UI",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear previous SQLite and accounting API records before batch run",
    )
    args = parser.parse_args()
    if args.batch:
        return run_batch(reset=args.reset)
    return run_server()


if __name__ == "__main__":
    raise SystemExit(main())
