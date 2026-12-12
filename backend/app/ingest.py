"""Document ingestion: unified PDF rendering (text or scanned) and image normalization."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pypdf
import pypdfium2 as pdfium
from PIL import Image, ImageOps


@dataclass
class IngestedDocument:
    filename: str
    file_path: Path
    file_type: str  # "pdf_text" | "pdf_scanned" | "image"
    page_count: int
    has_text_layer: bool
    embedded_text: str
    page_image_paths: list[Path]


def _render_pdf_pages(pdf_path: Path, preview_dir: Path, scale: float = 2.0) -> list[Path]:
    """Render every page of a PDF to PNG using pypdfium2 (no Poppler required)."""
    preview_dir.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(pdf_path))
    image_paths: list[Path] = []
    try:
        for idx in range(len(doc)):
            page = doc[idx]
            bitmap = page.render(scale=scale)
            pil_image = bitmap.to_pil()
            out_path = preview_dir / f"{pdf_path.stem}_p{idx + 1}.png"
            pil_image.save(out_path, format="PNG")
            image_paths.append(out_path)
    finally:
        doc.close()
    return image_paths


def _extract_pdf_text(pdf_path: Path) -> tuple[str, int]:
    reader = pypdf.PdfReader(str(pdf_path))
    pages_text: list[str] = []
    for idx, page in enumerate(reader.pages):
        txt = (page.extract_text() or "").strip()
        if txt:
            pages_text.append(f"--- Page {idx + 1} ---\n{txt}")
    return "\n\n".join(pages_text), len(reader.pages)


def _prepare_image(image_path: Path, preview_dir: Path) -> Path:
    preview_dir.mkdir(parents=True, exist_ok=True)
    out_path = preview_dir / f"{image_path.stem}_p1.png"
    with Image.open(image_path) as img:
        normalized = ImageOps.exif_transpose(img).convert("RGB")
        # Keep resolution sharp for Japanese kanji/numbers without excessive payload bloat
        max_dim = 2000
        if max(normalized.size) > max_dim:
            normalized.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        normalized.save(out_path, format="PNG")
    return out_path


def ingest_file(file_path: Path, preview_dir: Path) -> IngestedDocument:
    """Load a PDF or image invoice into normalized PNG page images + optional embedded text."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        embedded_text, page_count = _extract_pdf_text(file_path)
        has_text_layer = len(embedded_text.strip()) >= 30
        page_images = _render_pdf_pages(file_path, preview_dir)
        file_type = "pdf_text" if has_text_layer else "pdf_scanned"
        return IngestedDocument(
            filename=file_path.name,
            file_path=file_path,
            file_type=file_type,
            page_count=page_count,
            has_text_layer=has_text_layer,
            embedded_text=embedded_text,
            page_image_paths=page_images,
        )
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        out_path = _prepare_image(file_path, preview_dir)
        return IngestedDocument(
            filename=file_path.name,
            file_path=file_path,
            file_type="image",
            page_count=1,
            has_text_layer=False,
            embedded_text="",
            page_image_paths=[out_path],
        )
    raise ValueError(f"Unsupported invoice file format: {file_path.name}")
