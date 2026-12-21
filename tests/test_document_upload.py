"""Fotos (JPG/PNG) com legenda, PDF escaneado com OCR e aviso de texto ilegível.

Dados fictícios. O OCR real só roda onde o Tesseract está instalado; os demais
testes trocam o OCR por um dublê para não depender dele.
"""

import io

import pymupdf
import pytest

from app.documents import reader
from test_api import actor_headers, client, create_case  # noqa: F401

PHRASE = "Parede da sala com mancha de umidade"


def _picture(text=PHRASE, kind="png"):
    page = pymupdf.open().new_page(width=420, height=160)
    page.insert_text((20, 80), text, fontsize=16)
    return page.get_pixmap(dpi=150).tobytes(kind)


def _scanned_pdf(text=PHRASE):
    """PDF só com a imagem da página: nenhum texto embutido."""
    document = pymupdf.open()
    page = document.new_page(width=420, height=160)
    page.insert_image(page.rect, stream=_picture(text))
    return document.tobytes()


def _upload(client, case_id, name, data, media_type, caption="", endpoint="file", party="claimant"):
    return client.post(
        f"/cases/{case_id}/documents/{endpoint}",
        data={"submitted_by": party, "material_type": "evidence",
              "purpose": "Estado do imóvel na saída", "caption": caption},
        files={"file": (name, io.BytesIO(data), media_type)},
        headers=actor_headers(case_id, party),
    )


@pytest.fixture
def fake_ocr(monkeypatch):
    seen = []

    def ocr(page):
        seen.append(page)
        return "Texto lido pelo OCR: " + PHRASE

    monkeypatch.setattr(reader, "ocr_available", lambda: True)
    monkeypatch.setattr(reader, "ocr_page", ocr)
    return seen


@pytest.fixture
def no_ocr(monkeypatch):
    monkeypatch.setattr(reader, "ocr_available", lambda: False)


def _content(client, case_id, document_id):
    return client.get(f"/cases/{case_id}/documents/{document_id}/content").json()["content"]


def test_photo_with_caption_is_read_by_ocr_and_keeps_the_original(client, fake_ocr):
    case_id = create_case(client)["id"]
    picture = _picture()
    response = _upload(client, case_id, "sala.png", picture, "image/png",
                       caption="Foto da parede da sala no dia da entrega das chaves")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["text_source"] == "ocr" and body["legible"] is True and body["warning"] is None
    document = body["document"]
    assert document["original_media_type"] == "image/png"
    assert document["text_source"] == "ocr"
    assert document["caption"] == "Foto da parede da sala no dia da entrega das chaves"
    content = _content(client, case_id, document["id"])
    assert "Legenda de quem enviou: Foto da parede" in content
    assert "Texto lido na imagem por OCR" in content and PHRASE in content
    original = client.get(f"/cases/{case_id}/documents/{document['id']}/original")
    assert original.status_code == 200
    assert original.content == picture
    assert original.headers["content-type"].startswith("image/png")


def test_photo_without_legible_text_is_accepted_with_an_explicit_warning(client, no_ocr):
    case_id = create_case(client)["id"]
    jpeg = _picture(kind="jpg")
    captioned = _upload(client, case_id, "porta.jpg", jpeg, "image/jpeg",
                        caption="Porta do quarto com a fechadura quebrada")
    assert captioned.status_code == 201, captioned.text
    assert captioned.json()["text_source"] == "legenda"
    assert captioned.json()["warning"]
    assert captioned.json()["document"]["original_media_type"] == "image/jpeg"

    bare = _upload(client, case_id, "porta-2.jpeg", jpeg, "image/jpeg")
    assert bare.status_code == 201, bare.text
    body = bare.json()
    assert body["text_source"] == "sem_texto" and body["legible"] is False
    assert "não interpreta imagens" in body["warning"]
    assert "Sem texto legível" in _content(client, case_id, body["document"]["id"])


def test_scanned_pdf_goes_through_ocr(client, fake_ocr):
    case_id = create_case(client)["id"]
    response = _upload(client, case_id, "vistoria.pdf", _scanned_pdf(), "application/pdf", endpoint="pdf")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["text_source"] == "ocr" and body["ocr_pages"] == [1]
    assert "--- Page 1 (OCR) ---" in _content(client, case_id, body["document"]["id"])
    assert len(fake_ocr) == 1


def test_pdf_with_text_skips_ocr_and_keeps_the_same_content(client, fake_ocr):
    case_id = create_case(client)["id"]
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "Contrato de locação residencial com caução")
    response = _upload(client, case_id, "contrato.pdf", document.tobytes(), "application/pdf")
    assert response.status_code == 201, response.text
    assert response.json()["text_source"] == "texto"
    assert not fake_ocr
    content = _content(client, case_id, response.json()["document"]["id"])
    assert content.startswith("--- Page 1 ---\nContrato de locação")


def test_scanned_pdf_without_ocr_warns_instead_of_passing_silently(client, no_ocr):
    case_id = create_case(client)["id"]
    response = _upload(client, case_id, "vistoria.pdf", _scanned_pdf(), "application/pdf")
    assert response.status_code == 201, response.text
    assert response.json()["text_source"] == "sem_texto"
    assert response.json()["warning"]


@pytest.mark.parametrize("name,data,expected", [
    ("foto.pdf", b"\x89PNG\r\n\x1a\n" + b"0" * 40, "não corresponde"),
    ("foto.jpg", b"isto nao e uma imagem", "não corresponde"),
    ("planilha.xlsx", b"PK\x03\x04", "PDF, JPG ou PNG"),
    ("foto.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 4, "PNG corrompido"),
])
def test_files_are_typed_by_content_not_by_name(client, no_ocr, name, data, expected):
    case_id = create_case(client)["id"]
    response = _upload(client, case_id, name, data, "application/octet-stream")
    assert response.status_code == 400
    assert expected in response.json()["detail"]


def test_pdf_endpoint_still_accepts_only_pdf_and_caption_is_short(client, no_ocr):
    case_id = create_case(client)["id"]
    assert _upload(client, case_id, "foto.png", _picture(), "image/png", endpoint="pdf").status_code == 400
    long_caption = _upload(client, case_id, "foto.png", _picture(), "image/png", caption="x" * 281)
    assert long_caption.status_code == 400
    assert "280" in long_caption.json()["detail"]


def test_huge_image_is_refused_before_decoding(monkeypatch):
    monkeypatch.setattr(reader, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(reader.UnreadableFile, match="grande demais"):
        reader.read_upload("foto.png", _picture(), "")


def test_jpeg_size_is_read_from_the_header():
    page = pymupdf.open().new_page(width=200, height=100)
    jpeg = page.get_pixmap(dpi=72).tobytes("jpg")
    assert reader._image_size(jpeg, reader.JPEG) == (200, 100)


@pytest.mark.skipif(not reader.ocr_available(), reason="Tesseract não instalado")
def test_real_ocr_reads_a_scanned_page_and_a_photo():
    scanned = reader.read_upload("vistoria.pdf", _scanned_pdf(), "")
    assert scanned.text_source == "ocr"
    assert "mancha de umidade" in scanned.content
    photo = reader.read_upload("sala.png", _picture(), "Sala")
    assert photo.text_source == "ocr" and "umidade" in photo.content


def test_photo_links_to_the_rental_checklist(client, monkeypatch, fake_ocr):
    from test_rental_dispute import _open, _say

    key, _ = _open(client, monkeypatch, lock=False)
    uploaded = _upload(client, key, "vistoria-saida.jpg", _picture(kind="jpg"), "image/jpeg",
                       caption="Box do banheiro trincado na vistoria de saída")
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()["document"]["id"]
    linked = _say(client, key, "claimant", target="checklist", item="fotos",
                  stance="vincula", document_id=document_id)
    assert linked.status_code == 201, linked.text
    item = next(i for i in linked.json()["checklist"] if i["key"] == "fotos")
    assert [doc["id"] for doc in item["documents"]] == [document_id]


def _mixed_pdf(scanned_pages):
    """Primeira página com texto; as seguintes só com a imagem da página."""
    document = pymupdf.open()
    document.new_page(width=420, height=160).insert_text((20, 80), "Laudo de vistoria de saída, página de texto")
    for _ in range(scanned_pages):
        page = document.new_page(width=420, height=160)
        page.insert_image(page.rect, stream=_picture())
    return document.tobytes()


def test_ocr_limit_counts_attempts_and_partial_reading_is_reported(client, monkeypatch):
    calls = []
    monkeypatch.setattr(reader, "ocr_available", lambda: True)
    monkeypatch.setattr(reader, "ocr_page", lambda page: calls.append(page) or "")  # páginas ilegíveis
    monkeypatch.setattr(reader, "OCR_MAX_PAGES", 2)
    reading = reader.read_upload("vistoria.pdf", _mixed_pdf(4), "")
    assert len(calls) == 2  # o limite vale para tentativas, não para acertos
    assert reading.text_source == "texto"
    assert reading.unread_pages == [2, 3, 4, 5] and reading.skipped_pages == [4, 5]


def test_upload_warns_when_some_pages_were_not_read(client, fake_ocr, monkeypatch):
    monkeypatch.setattr(reader, "OCR_MAX_PAGES", 1)
    case_id = create_case(client)["id"]
    response = _upload(client, case_id, "vistoria.pdf", _mixed_pdf(2), "application/pdf")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["text_source"] == "ocr" and body["legible"] is True
    assert body["unread_pages"] == [3]
    assert "página(s) 3" in body["warning"] and "limite" in body["warning"]
    assert "limite de páginas com OCR atingido" in _content(client, case_id, body["document"]["id"])


def test_scanned_page_with_a_text_header_still_goes_through_ocr(fake_ocr):
    document = pymupdf.open()
    page = document.new_page(width=420, height=300)
    page.insert_image(pymupdf.Rect(0, 40, 420, 300), stream=_picture())
    page.insert_text((20, 20), "Imobiliária Fictícia · Laudo de vistoria · página 1")
    reading = reader.read_upload("vistoria.pdf", document.tobytes(), "")
    assert reading.text_source == "ocr" and reading.ocr_pages == [1]
    assert PHRASE in reading.content


def test_text_pdf_with_a_small_logo_does_not_go_through_ocr(fake_ocr):
    document = pymupdf.open()
    page = document.new_page(width=420, height=300)
    page.insert_image(pymupdf.Rect(10, 10, 60, 40), stream=_picture())
    page.insert_text((20, 80), "Contrato de locação residencial")
    reading = reader.read_upload("contrato.pdf", document.tobytes(), "")
    assert reading.text_source == "texto" and not fake_ocr


def _photo_page_with_caption(caption="Foto 3: banheiro social, box trincado"):
    document = pymupdf.open()
    page = document.new_page(width=420, height=300)
    page.insert_image(pymupdf.Rect(0, 0, 420, 260), stream=_picture())
    page.insert_text((20, 285), caption)
    return document.tobytes()


def test_ocr_never_drops_the_embedded_caption_of_a_photo_page(fake_ocr):
    reading = reader.read_upload("fotos.pdf", _photo_page_with_caption(), "")
    assert reading.ocr_pages == [1]
    assert "Foto 3: banheiro social, box trincado" in reading.content
    assert PHRASE in reading.content


def test_scanned_page_left_with_only_its_header_is_reported_as_unread(client, no_ocr):
    case_id = create_case(client)["id"]
    response = _upload(client, case_id, "fotos.pdf", _photo_page_with_caption(), "application/pdf")
    assert response.status_code == 201, response.text
    body = response.json()
    # O cabeçalho entra, mas o corpo digitalizado não: a leitura é parcial.
    assert body["text_source"] == "texto" and body["unread_pages"] == [1]
    assert body["warning"] and "página(s) 1" in body["warning"]


def test_header_page_past_the_ocr_limit_is_marked_and_warned(monkeypatch, fake_ocr):
    monkeypatch.setattr(reader, "OCR_MAX_PAGES", 0)
    reading = reader.read_upload("fotos.pdf", _photo_page_with_caption(), "")
    assert reading.unread_pages == [1] and reading.skipped_pages == [1]
    assert "Foto 3: banheiro social" in reading.content
    assert "limite de páginas com OCR atingido" in reading.content


@pytest.mark.parametrize("ocr_limit", [None, 0])
def test_short_text_page_without_images_counts_as_read(monkeypatch, no_ocr, ocr_limit):
    if ocr_limit is not None:
        monkeypatch.setattr(reader, "ocr_available", lambda: True)
        monkeypatch.setattr(reader, "OCR_MAX_PAGES", ocr_limit)
    document = pymupdf.open()
    document.new_page(width=420, height=300).insert_text((20, 80), "Contrato de locação residencial, cláusulas 1 a 12")
    document.new_page(width=420, height=300).insert_text((20, 80), "Fim.")
    reading = reader.read_upload("contrato.pdf", document.tobytes(), "")
    assert reading.text_source == "texto" and reading.unread_pages == []
    assert "Fim." in reading.content and "limite de páginas" not in reading.content
