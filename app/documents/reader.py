"""Leitura de arquivos enviados: PDF (com texto ou escaneado), JPEG e PNG.

O texto lido é o que entra nos autos e no que a IA lê. Nada aqui interpreta
imagens: de uma foto só entram a legenda escrita por quem a enviou e o texto
que o OCR (Tesseract) conseguir ler nela. Quando não há texto legível, o
documento é aceito assim mesmo, marcado como "sem_texto", e a interface avisa
que a Valinor não sabe o que ele mostra.
"""

from __future__ import annotations

import logging
import struct
from dataclasses import dataclass, field
from functools import lru_cache
from typing import List, Optional

import pymupdf

logger = logging.getLogger(__name__)

PDF = "application/pdf"
JPEG = "image/jpeg"
PNG = "image/png"
EXTENSIONS = {".pdf": PDF, ".jpg": JPEG, ".jpeg": JPEG, ".png": PNG}
SIGNATURES = ((b"%PDF-", PDF), (b"\xff\xd8\xff", JPEG), (b"\x89PNG\r\n\x1a\n", PNG))

# Página com menos caracteres que isso é tratada como imagem escaneada.
MIN_PAGE_TEXT = 20
# Página coberta por imagem e com pouco texto (cabeçalho, rodapé, número de
# página sobre um scan) também passa pelo OCR.
SCAN_COVERAGE = 0.5
SCAN_MAX_TEXT = 200
# Limites para o OCR não virar gargalo: páginas por PDF, lado máximo da
# imagem renderizada e tamanho da foto em megapixels.
OCR_MAX_PAGES = 20
OCR_MAX_SIDE_PX = 2500
MAX_IMAGE_PIXELS = 60_000_000
OCR_LANGUAGE = "por"
CAPTION_MAX = 280

NO_TEXT_NOTICE = (
    "[Sem texto legível. A Valinor não interpreta imagens: para que este "
    "material seja considerado, descreva em texto o que ele mostra.]"
)


class UnreadableFile(ValueError):
    """Arquivo que não é o que diz ser, está corrompido ou é grande demais."""


@dataclass
class Reading:
    content: str
    media_type: str
    text_source: str  # texto | ocr | legenda | sem_texto
    ocr_pages: List[int]
    preview: str
    # Páginas que ficaram sem texto num PDF que, no resto, foi lido: em
    # branco, ilegíveis para o OCR ou além do limite de páginas com OCR.
    unread_pages: List[int] = field(default_factory=list)
    skipped_pages: List[int] = field(default_factory=list)


def media_type_of(filename: str, data: bytes) -> str:
    """Tipo pelo conteúdo, conferido com a extensão. Nunca só pelo nome."""
    name = (filename or "").lower()
    extension = name[name.rfind("."):] if "." in name else ""
    declared = EXTENSIONS.get(extension)
    if declared is None:
        raise UnreadableFile("Envie PDF, JPG ou PNG.")
    actual = next((kind for magic, kind in SIGNATURES if data.startswith(magic)), None)
    if actual is None or actual != declared:
        raise UnreadableFile("O conteúdo do arquivo não corresponde a um PDF, JPG ou PNG.")
    return actual


@lru_cache(maxsize=1)
def ocr_available() -> bool:
    try:
        return bool(pymupdf.get_tessdata())
    except Exception:  # Tesseract ausente: o envio segue, com aviso.
        return False


def ocr_page(page: "pymupdf.Page") -> str:
    """Texto lido por OCR numa página. Resolução limitada pelo lado maior."""
    longest = max(page.rect.width, page.rect.height) or 1
    dpi = int(max(72, min(300, 72 * OCR_MAX_SIDE_PX / longest)))
    textpage = page.get_textpage_ocr(language=OCR_LANGUAGE, dpi=dpi, full=True)
    return textpage.extractText()


def _try_ocr(page) -> Optional[str]:
    if not ocr_available():
        return None
    try:
        return ocr_page(page)
    except Exception as exc:
        logger.warning("ocr_failed error=%s", type(exc).__name__)
        return None


def _legible(text: Optional[str]) -> bool:
    return bool(text) and len(text.strip()) >= MIN_PAGE_TEXT


def _image_coverage(page) -> float:
    """Fração da página coberta por imagens (0 quando não há nenhuma)."""
    try:
        area = abs(page.rect) or 1
        covered = sum(abs(pymupdf.Rect(info["bbox"]) & page.rect) for info in page.get_image_info())
    except Exception:
        return 0.0
    return covered / area


def _looks_scanned(page, text: str) -> bool:
    if not _legible(text):
        return True
    if len(text.strip()) >= SCAN_MAX_TEXT:
        return False
    return _image_coverage(page) >= SCAN_COVERAGE


def _normalized(text: str) -> str:
    return " ".join(text.split()).casefold()


def _merge_ocr(embedded: str, scanned: str) -> str:
    """Junta o texto embutido ao do OCR sem perder nenhum dos dois.

    O OCR lê a página inteira; o texto embutido (legenda, cabeçalho) só é
    dispensado quando o OCR já o reproduz.
    """
    embedded, scanned = embedded.strip(), scanned.strip()
    if not embedded or _normalized(embedded) in _normalized(scanned):
        return scanned
    return f"{embedded}\n\n[Texto lido por OCR]\n{scanned}"


def _image_size(data: bytes, media_type: str) -> tuple[int, int]:
    """Largura e altura lidas do cabeçalho, sem decodificar a imagem."""
    if media_type == PNG:
        if len(data) < 24 or data[12:16] != b"IHDR":
            raise UnreadableFile("PNG corrompido.")
        width, height = struct.unpack(">II", data[16:24])
        return width, height
    index = 2
    while index + 9 < len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        marker = data[index + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            index += 1 if marker == 0xFF else 2
            continue
        length = struct.unpack(">H", data[index + 2:index + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[index + 5:index + 9])
            return width, height
        index += 2 + length
    raise UnreadableFile("JPG corrompido.")


def _caption_block(caption: str) -> str:
    return f"Legenda de quem enviou: {caption}" if caption else ""


def read_pdf(data: bytes, caption: str = "") -> Reading:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise UnreadableFile(f"Falha ao ler PDF: {type(exc).__name__}") from exc
    pages, ocr_pages, unread, skipped, attempts, legible = [], [], [], [], 0, False
    for number, page in enumerate(document, start=1):
        text = page.get_text("text")
        body_read = True
        if _looks_scanned(page, text):
            # O limite conta tentativas, não acertos: páginas em branco também
            # custam uma passada de OCR.
            scanned = None
            if attempts < OCR_MAX_PAGES and ocr_available():
                attempts += 1
                scanned = _try_ocr(page)
            elif ocr_available():
                skipped.append(number)
            if _legible(scanned):
                ocr_pages.append(number)
                text = _merge_ocr(text, scanned)
            elif _image_coverage(page) > 0:
                # Sem OCR legível, o corpo da página escaneada ficou de fora,
                # mesmo que sobre um cabeçalho ou uma legenda embutida. Página
                # curta sem imagem nenhuma (assinatura, "fim") foi lida inteira.
                body_read = False
        if not body_read or not text.strip():
            unread.append(number)
        legible = legible or bool(text.strip())
        marker = f"--- Page {number} (OCR) ---" if number in ocr_pages else f"--- Page {number} ---"
        if number in skipped and number in unread:
            text = "\n".join(filter(None, [text.strip(), "[Página não lida: limite de páginas com OCR atingido.]"]))
        pages.append(f"\n{marker}\n{text}")
    body = "\n".join(pages).strip()
    if not legible:
        source = "legenda" if caption else "sem_texto"
        body = "\n".join(filter(None, [body, NO_TEXT_NOTICE]))
        unread, skipped = [], []  # o aviso do documento inteiro já cobre
    else:
        source = "ocr" if ocr_pages else "texto"
    content = "\n\n".join(filter(None, [_caption_block(caption), body]))
    return Reading(content, PDF, source, ocr_pages, content[:1000], unread, skipped)


def read_image(data: bytes, media_type: str, filename: str, caption: str = "") -> Reading:
    width, height = _image_size(data, media_type)
    if not width or not height:
        raise UnreadableFile("Imagem sem dimensões válidas.")
    if width * height > MAX_IMAGE_PIXELS:
        raise UnreadableFile("Imagem grande demais. Reduza a resolução e envie de novo.")
    try:
        image = pymupdf.open(stream=data, filetype="png" if media_type == PNG else "jpeg")
        page = pymupdf.open("pdf", image.convert_to_pdf())[0]
    except Exception as exc:
        raise UnreadableFile(f"Falha ao ler a imagem: {type(exc).__name__}") from exc
    scanned = _try_ocr(page)
    ocr_text = scanned.strip() if _legible(scanned) else ""
    parts = [f"--- Imagem: {filename} ---", _caption_block(caption)]
    if ocr_text:
        parts.append(f"Texto lido na imagem por OCR:\n{ocr_text}")
        source = "ocr"
    elif caption:
        source = "legenda"
    else:
        parts.append(NO_TEXT_NOTICE)
        source = "sem_texto"
    content = "\n".join(filter(None, parts))
    return Reading(content, media_type, source, [1] if ocr_text else [], content[:1000])


def read_upload(filename: str, data: bytes, caption: str = "") -> Reading:
    caption = " ".join((caption or "").split())
    if len(caption) > CAPTION_MAX:
        raise UnreadableFile(f"A legenda tem no máximo {CAPTION_MAX} caracteres.")
    media_type = media_type_of(filename, data)
    if media_type == PDF:
        return read_pdf(data, caption)
    return read_image(data, media_type, filename, caption)
