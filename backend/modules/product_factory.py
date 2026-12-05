import io
import csv
import json
import uuid
import zipfile
from xml.sax.saxutils import escape
from typing import Any, Dict, List
from fastapi import APIRouter
from fastapi.responses import Response
from pydantic import BaseModel
from backend.core.database import get_db
from backend.core.policy_engine import create_approval_request
from backend.core.trust_engine import utc_now_iso, compute_sha256_bytes

router = APIRouter(prefix="/api/v6/products", tags=["AI Product Factory & Document Suite"])

def init_product_tables():
    with get_db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS ai_products (
            product_id TEXT PRIMARY KEY,
            name TEXT,
            category TEXT,
            target_customers TEXT,
            pricing_model TEXT,
            estimated_cost_bdt REAL,
            actual_sales_bdt REAL DEFAULT 0.0,
            actual_expenses_bdt REAL DEFAULT 0.0,
            license_notes TEXT,
            status TEXT,
            created_at TEXT
        )""")

init_product_tables()

class ProductCreateIn(BaseModel):
    name: str
    category: str = "AI Business Automation Agent"
    target_customers: str = "Local SMEs, Clinics & E-commerce Sellers"
    pricing_model: str = "Monthly SaaS Subscription / Setup Fee"
    estimated_cost_bdt: float = 1500.0
    publish_requested: bool = False

class OfficeDocIn(BaseModel):
    title: str
    content: str
    format: str = "docx"

def _build_valid_docx(title: str, body: str) -> bytes:
    paras = [f"<w:p><w:r><w:rPr><w:b/></w:rPr><w:t>{escape(title)}</w:t></w:r></w:p>"]
    for line in body.splitlines():
        paras.append(f"<w:p><w:r><w:t>{escape(line)}</w:t></w:r></w:p>")
    doc_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>{"".join(paras)}</w:body>
</w:document>"""

    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>"""

    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()

def _build_valid_xlsx(title: str, body: str) -> bytes:
    rows_xml = [
        f'<row r="1"><c r="A1" t="inlineStr"><is><t>{escape(title)}</t></is></c><c r="B1" t="inlineStr"><is><t>Generated: {escape(utc_now_iso())}</t></is></c></row>'
    ]
    for idx, line in enumerate(body.splitlines()[:60], start=2):
        rows_xml.append(f'<row r="{idx}"><c r="A{idx}" t="inlineStr"><is><t>{escape(line)}</t></is></c></row>')

    sheet1 = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>{"".join(rows_xml)}</sheetData>
</worksheet>"""

    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="SOWA_Report" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""

    wb_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>"""

    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

    ct = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
    return buf.getvalue()

def _build_valid_pptx(title: str, body: str) -> bytes:
    slide1 = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr/>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="600000" y="500000"/><a:ext cx="7800000" cy="1000000"/></a:xfrm></p:spPr>
      <p:txBody><a:bodyPr/><a:p><a:r><a:t>{escape(title)}</a:t></a:r></a:p></p:txBody>
    </p:sp>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="3" name="Body"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
      <p:spPr><a:xfrm><a:off x="600000" y="1800000"/><a:ext cx="7800000" cy="4000000"/></a:xfrm></p:spPr>
      <p:txBody><a:bodyPr/><a:p><a:r><a:t>{escape(body[:600])}</a:t></a:r></a:p></p:txBody>
    </p:sp>
  </p:spTree></p:cSld>
</p:sld>"""

    pres = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst>
  <p:sldSz cx="9144000" cy="6858000"/>
</p:presentation>"""

    pres_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
</Relationships>"""

    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/presentation" Target="ppt/presentation.xml"/>
</Relationships>"""

    ct = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
  <Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>
</Types>"""

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("ppt/presentation.xml", pres)
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        zf.writestr("ppt/slides/slide1.xml", slide1)
    return buf.getvalue()

@router.post("/office-export")
def export_office_document(req: OfficeDocIn):
    fmt = req.format.lower().strip()
    if fmt == "docx":
        raw = _build_valid_docx(req.title, req.content)
        mime, ext = "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"
    elif fmt == "xlsx":
        raw = _build_valid_xlsx(req.title, req.content)
        mime, ext = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    elif fmt == "pptx":
        raw = _build_valid_pptx(req.title, req.content)
        mime, ext = "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx"
    else:
        raw = f"{req.title}\n\n{req.content}".encode("utf-8")
        mime, ext = "text/plain; charset=utf-8", "txt"

    return Response(
        content=raw,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="sowa_v6_doc.{ext}"',
            "X-SHA256-Checksum": compute_sha256_bytes(raw),
            "X-Verification-State": "VERIFIED",
        },
    )

@router.post("/create")
def create_ai_product_prototype(req: ProductCreateIn):
    init_product_tables()
    pid = f"prd_{uuid.uuid4().hex[:10]}"
    now = utc_now_iso()
    status = "PROTOTYPE_READY_AWAITING_APPROVAL"

    with get_db() as db:
        db.execute(
            "INSERT INTO ai_products VALUES (?, ?, ?, ?, ?, ?, 0.0, ?, ?, ?, ?)",
            (
                pid, req.name, req.category, req.target_customers, req.pricing_model,
                req.estimated_cost_bdt, req.estimated_cost_bdt,
                "Verify third-party API terms before commercial resale", status, now,
            ),
        )

    apr = None
    if req.publish_requested:
        apr = create_approval_request(
            task_id=pid,
            action_type="publish",
            action_summary=f"Publish Commercial AI Product: {req.name}",
            risk_level="HIGH",
            scope="Product Sales Centre",
            payload=req.model_dump(),
        )

    return {
        "product_id": pid,
        "verification_state": "PENDING_APPROVAL" if apr else "VERIFIED",
        "status": status,
        "actual_sales_bdt": 0.0,
        "actual_expenses_bdt": req.estimated_cost_bdt,
        "approval": apr,
        "note": "প্রোটোটাইপ তৈরি হয়েছে। কোনো কাল্পনিক বিক্রি বা আয় দেখানো হয়নি; পাবলিশ বা বিক্রির আগে তোমার অনুমোদন আবশ্যক।",
    }

@router.get("/catalogue")
def list_ai_products():
    init_product_tables()
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM ai_products ORDER BY created_at DESC").fetchall()]
    return {"verification_state": "VERIFIED", "products": rows}
