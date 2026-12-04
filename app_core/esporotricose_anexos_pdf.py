"""Acrescenta as páginas de impressão dos anexos à ficha de esporotricose."""

from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from PIL import Image, ImageOps
import pymupdf
from reportlab.lib.pagesizes import A4, landscape


def _abrir_office(caminho):
    if os.name == "nt":
        executavel = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "LibreOffice/program/soffice.com"
        if not executavel.is_file():
            raise FileNotFoundError("LibreOffice")
    else:
        executavel = shutil.which("soffice")
        if not executavel:
            raise FileNotFoundError("LibreOffice")
    with TemporaryDirectory(prefix="vsatt-ficha-") as temporario:
        pasta = Path(temporario)
        perfil = pasta / "perfil"
        subprocess.run(
            [str(executavel), f"-env:UserInstallation={perfil.as_uri()}", "--headless", "--norestore",
             "--convert-to", "pdf", "--outdir", str(pasta), str(caminho)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        return pymupdf.open(stream=(pasta / f"{caminho.stem}.pdf").read_bytes(), filetype="pdf")


def _abrir_anexo(caminho):
    extensao = caminho.suffix.lower()
    if extensao == ".pdf":
        return pymupdf.open(str(caminho), filetype="pdf")
    if extensao in {".doc", ".docx", ".xls", ".xlsx"}:
        return _abrir_office(caminho)
    if extensao in {".jpg", ".jpeg", ".jfif", ".png"}:
        with Image.open(caminho, formats=("JPEG", "PNG")) as origem:
            with ImageOps.exif_transpose(origem) as orientada, orientada.convert("RGBA") as rgba:
                with Image.new("RGB", rgba.size, "white") as imagem:
                    imagem.paste(rgba, mask=rgba.getchannel("A"))
                    dados = BytesIO()
                    imagem.save(dados, format="PDF", resolution=150, quality=90)
        return pymupdf.open(stream=dados.getvalue(), filetype="pdf")
    raise ValueError("Formato de anexo desconhecido")


def _adicionar_paginas(destino, origem):
    if origem.needs_pass or not origem.page_count:
        raise ValueError("PDF protegido ou vazio")
    if origem.has_annots() or origem.is_form_pdf:
        origem.bake()
    for pagina in origem:
        if pagina.rotation:
            pagina.remove_rotation()
        tamanho = landscape(A4) if pagina.rect.width > pagina.rect.height else A4
        folha = destino.new_page(width=tamanho[0], height=tamanho[1])
        if pagina.get_contents():
            margem = 24
            area = pymupdf.Rect(margem, margem, folha.rect.width - margem, folha.rect.height - margem)
            folha.show_pdf_page(area, origem, pagina.number)


def _pagina_indisponivel(destino, nome):
    folha = destino.new_page(width=A4[0], height=A4[1])
    margem = 48
    centro = folha.rect.height / 2
    folha.insert_htmlbox(
        pymupdf.Rect(margem, centro - 60, folha.rect.width - margem, centro + 60),
        f"<h2>Anexo indisponível para impressão</h2><p>{escape(nome or 'Arquivo sem nome')}</p>"
        "<p>Consulte o arquivo original na seção Anexos da ficha.</p>",
        css="body { font-family: sans-serif; text-align: center; color: #176441; }",
    )


def adicionar_anexos(ficha, anexos):
    with pymupdf.open(stream=ficha.getvalue(), filetype="pdf") as destino:
        for nome, caminho in anexos:
            primeira_pagina = destino.page_count
            try:
                if caminho is None:
                    raise FileNotFoundError
                with _abrir_anexo(caminho) as origem:
                    _adicionar_paginas(destino, origem)
            except (OSError, ValueError, RuntimeError, Image.DecompressionBombError, subprocess.SubprocessError):
                # Se um arquivo falhar durante a leitura, substitui só as páginas dele pelo aviso.
                if destino.page_count > primeira_pagina:
                    destino.delete_pages(primeira_pagina, destino.page_count - 1)
                _pagina_indisponivel(destino, nome)
        return BytesIO(destino.tobytes(garbage=3, deflate=True))
