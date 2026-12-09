import io
import zipfile
from pathlib import Path
from xml.etree import ElementTree
import httpx
from fastapi import HTTPException
from app.config import settings
from app.models import ClinicalDocument, User
from app.services import audit
from .parser import blank_data, extract_text_fields, value_map

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".docx", ".txt"}
MIME_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".webp": "image/webp", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
              ".txt": "text/plain"}

def validate_file(name, content):
    suffix = Path(name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS: raise HTTPException(415, "Unsupported document format")
    if not content or len(content) > settings.max_upload_mb * 1024 * 1024: raise HTTPException(413 if content else 422, "Document is empty or exceeds the upload limit")
    valid = {".pdf": content.startswith(b"%PDF-"), ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
             ".jpg": content.startswith(b"\xff\xd8\xff"), ".jpeg": content.startswith(b"\xff\xd8\xff"),
             ".gif": content.startswith((b"GIF87a", b"GIF89a")), ".webp": content.startswith(b"RIFF") and content[8:12] == b"WEBP",
             ".docx": content.startswith(b"PK\x03\x04"), ".txt": True}
    if not valid[suffix]: raise HTTPException(415, "File content does not match its extension")
    if suffix == ".docx":
        try: read_docx(content)
        except ValueError as error: raise HTTPException(415, str(error)) from error
    return suffix

def read_docx(content):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 5_000_000: raise ValueError("DOCX text is too large")
            xml = archive.read("word/document.xml")
        root = ElementTree.fromstring(xml)
        return "\n".join("".join(node.itertext()) for node in root.iter() if node.tag.endswith("}p"))
    except (KeyError, zipfile.BadZipFile, ElementTree.ParseError, ValueError):
        raise ValueError("The DOCX document is malformed or too large")

def resize_image(content, suffix):
    from PIL import Image, ImageOps
    opened = ImageOps.exif_transpose(Image.open(io.BytesIO(content)))
    if opened.mode in {"RGBA", "LA"}:
        rgba = opened.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    else: image = opened.convert("RGB")
    for size in (2600, 2000, 1600, 1300, 1000):
        copy = image.copy(); copy.thumbnail((size, size))
        output = io.BytesIO(); copy.save(output, format="JPEG", quality=80, optimize=True)
        if len(output.getvalue()) <= settings.ocr_space_max_kb * 1024: return output.getvalue(), "jpg"
    raise ValueError("Image is too large to process safely")

def ocr_text(content, suffix):
    if not settings.ocr_space_api_key: raise ValueError("OCR is not configured: set OCR_SPACE_API_KEY in backend/.env")
    if suffix in {".jpg", ".jpeg", ".png", ".gif", ".webp"} and (suffix == ".webp" or len(content) > settings.ocr_space_max_kb * 1024):
        content, suffix = resize_image(content, suffix)
    if len(content) > settings.ocr_space_max_kb * 1024: raise ValueError("Document exceeds OCR_SPACE_MAX_KB")
    engines = [settings.ocr_space_engine] + ([2] if settings.ocr_space_engine != 2 else [])
    last_error = ""
    for engine in engines:
        try:
            image_type = "PDF" if suffix == ".pdf" else "GIF" if suffix == ".gif" else "PNG" if suffix == ".png" else "JPG"
            language = "auto" if engine >= 2 else "eng"
            response = httpx.post(settings.ocr_space_url, headers={"apikey": settings.ocr_space_api_key},
                                  data={"language": language, "OCREngine": str(engine), "filetype": image_type,
                                        "detectOrientation": "true", "scale": "true", "isTable": "true"},
                                  files={"file": (f"document{suffix}", content, MIME_TYPES[suffix])}, timeout=180)
            response.raise_for_status(); result = response.json()
            if not result.get("IsErroredOnProcessing"):
                text = "\n".join(item.get("ParsedText", "") for item in result.get("ParsedResults", []))
                if text.strip(): return text
            service_error = result.get("ErrorMessage")
            if service_error: last_error = str(service_error)
        except httpx.HTTPStatusError as error:
            if error.response.status_code in {401, 403}: raise ValueError("OCR.space API key is invalid") from error
            last_error = error.response.text[:300]
        except httpx.HTTPError as error:
            last_error = str(error)[:300]
        except (ValueError, KeyError):
            last_error = response.text[:300] if "response" in locals() else "OCR.space returned an invalid response"
            continue
    raise ValueError(f"OCR.space could not read the document: {last_error or 'no text was detected'}")

def extract_document(document_id, session_factory, upload_dir):
    db = session_factory()
    try:
        document = db.get(ClinicalDocument, document_id)
        if not document or document.status not in {"draft", "rejected"}: return
        path = upload_dir / document.storage_name
        try:
            content = path.read_bytes()
            suffix = Path(document.storage_name).suffix.lower()
            if suffix == ".txt": text = content.decode("utf-8", errors="replace")
            elif suffix == ".docx": text = read_docx(content)
            else: text = ocr_text(content, suffix)
            if not text.strip(): raise ValueError("The document contains no readable text")
            text = text[:500_000]
            extracted = extract_text_fields(text)
            if document.status not in {"draft", "rejected"}: return
            baseline = document.ai_output or blank_data(document.document_type)
            if value_map(document.data or {}) != value_map(baseline): return
            document.text = text[:500_000]; document.data = extracted; document.ai_output = extracted
            if document.document_type == "other": document.document_type = extracted["document_type"]
            document.extraction_status = "completed"
            document.extraction_error = None; document.ai_model = "OCR.space + rules" if suffix not in {".txt", ".docx"} else "Rules"
        except Exception as error:
            document.extraction_status = "failed"; document.extraction_error = str(error)[:500]
            document.data = blank_data(document.document_type); document.ai_output = None
        owner = db.get(User, document.created_by_id)
        audit(db, owner, "document.extract", "clinical_document", document.id,
              {"extraction_status": document.extraction_status}, hospital_id=document.hospital_id)
        db.commit()
    finally: db.close()

