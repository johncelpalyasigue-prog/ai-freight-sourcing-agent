import csv
import io
import re
from pathlib import Path
from typing import Any
import openpyxl
import pdfplumber
from app.config import ATTACHMENTS_DIR

ALLOWED_EXTENSIONS = {".pdf", ".xlsx", ".xls", ".csv", ".txt", ".png", ".jpg", ".jpeg", ".webp"}
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024  # 15 MB


def sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", base).strip("._")
    return cleaned or "attachment.bin"


def save_attachment_bytes(forwarder_id: int, filename: str, content: bytes) -> dict[str, Any] | None:
    if not content or len(content) > MAX_ATTACHMENT_BYTES:
        return None
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return None

    target_dir = ATTACHMENTS_DIR / str(forwarder_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / safe_name
    counter = 1
    while target_path.exists():
        stem = Path(safe_name).stem
        target_path = target_dir / f"{stem}_{counter}{ext}"
        counter += 1

    target_path.write_bytes(content)
    extracted = extract_text_from_file(target_path)
    return {
        "filename": target_path.name,
        "path": str(target_path),
        "size_bytes": len(content),
        "extracted_text": extracted[:12000],
        "preview": extracted[:500],
    }


def extract_text_from_file(path: Path) -> str:
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            return _extract_pdf(path)
        if ext == ".xlsx":
            return _extract_xlsx(path)
        if ext == ".xls":
            return _extract_xls(path)
        if ext == ".csv":
            return _extract_csv(path)
        if ext == ".txt":
            return path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return f"[Attachment extraction error for {path.name}: {exc}]"
    return ""


def _extract_pdf(path: Path) -> str:
    chunks: list[str] = []
    with pdfplumber.open(path) as pdf:
        for idx, page in enumerate(pdf.pages[:15], start=1):
            text = page.extract_text() or ""
            if text.strip():
                chunks.append(f"--- Page {idx} ---\n{text.strip()}")
            tables = page.extract_tables() or []
            for t_idx, table in enumerate(tables, start=1):
                rows = [
                    " | ".join((cell or "").replace("\n", " ").strip() for cell in row)
                    for row in table
                    if any(cell and str(cell).strip() for cell in row)
                ]
                if rows:
                    chunks.append(f"[Page {idx} Table {t_idx}]\n" + "\n".join(rows))
    return "\n\n".join(chunks)


def _extract_xlsx(path: Path) -> str:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    chunks: list[str] = []
    try:
        for sheet_name in wb.sheetnames[:8]:
            ws = wb[sheet_name]
            rows: list[str] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if r_idx >= 120:
                    break
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    rows.append(" | ".join(vals))
            if rows:
                chunks.append(f"--- Sheet: {sheet_name} ---\n" + "\n".join(rows))
    finally:
        wb.close()
    return "\n\n".join(chunks)


def _extract_xls(path: Path) -> str:
    import xlrd

    book = xlrd.open_workbook(str(path))
    chunks: list[str] = []
    for sheet in book.sheets()[:8]:
        rows: list[str] = []
        for r_idx in range(min(sheet.nrows, 120)):
            vals = [str(sheet.cell_value(r_idx, c)).strip() for c in range(sheet.ncols)]
            vals = [v for v in vals if v]
            if vals:
                rows.append(" | ".join(vals))
        if rows:
            chunks.append(f"--- Sheet: {sheet.name} ---\n" + "\n".join(rows))
    return "\n\n".join(chunks)


def _extract_csv(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    reader = csv.reader(io.StringIO(raw))
    lines = []
    for idx, row in enumerate(reader):
        if idx >= 120:
            break
        if any(cell.strip() for cell in row):
            lines.append(" | ".join(cell.strip() for cell in row))
    return "\n".join(lines)
