"""Acrescenta as páginas de impressão dos anexos à ficha de esporotricose."""

from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from PIL import ExifTags, Image, ImageOps
import pymupdf
from reportlab.lib.pagesizes import A4, landscape


FORMATOS_IMAGEM = {".jpg": "JPEG", ".jpeg": "JPEG", ".jfif": "JPEG", ".png": "PNG", ".webp": "WEBP"}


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
        filtro = "writer_pdf_Export" if caminho.suffix.lower() in {".doc", ".docx"} else "calc_pdf_Export"
        opcoes = json.dumps({
            "UseLosslessCompression": {"type": "boolean", "value": "true"},
            "ReduceImageResolution": {"type": "boolean", "value": "false"},
        }, separators=(",", ":"))
        subprocess.run(
            [str(executavel), f"-env:UserInstallation={perfil.as_uri()}", "--headless", "--norestore",
             "--convert-to", f"pdf:{filtro}:{opcoes}", "--outdir", str(pasta), str(caminho)],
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
    raise ValueError("Formato de anexo desconhecido")


def _folha_anexo(destino, horizontal):
    largura, altura = landscape(A4) if horizontal else A4
    folha = destino.new_page(width=largura, height=altura)
    margem = 24
    return folha, pymupdf.Rect(margem, margem, largura - margem, altura - margem)


def _adicionar_imagem(destino, caminho):
    with Image.open(caminho, formats=(FORMATOS_IMAGEM[caminho.suffix.lower()],)) as imagem:
        orientacao = imagem.getexif().get(ExifTags.Base.Orientation, 1)
        largura, altura = imagem.size
        if orientacao in {5, 6, 7, 8}:
            largura, altura = altura, largura
        folha, area = _folha_anexo(destino, largura > altura)
        if imagem.format == "WEBP" or orientacao in {2, 4, 5, 7}:
            # O PDF recebe os pixels em PNG quando a imagem exige decodificação ou espelhamento.
            with BytesIO() as dados, ImageOps.exif_transpose(imagem) as orientada:
                if orientada.mode == "CMYK":
                    with orientada.convert("RGB") as rgb:
                        rgb.save(dados, format="PNG")
                else:
                    orientada.save(dados, format="PNG")
                folha.insert_image(area, stream=dados.getvalue())
        else:
            rotacao = {3: 180, 6: 270, 8: 90}.get(orientacao, 0)
            folha.insert_image(area, filename=str(caminho), rotate=rotacao)


def _adicionar_paginas(destino, origem):
    if origem.needs_pass or not origem.page_count:
        raise ValueError("PDF protegido ou vazio")
    if origem.has_annots() or origem.is_form_pdf:
        origem.bake()
    for pagina in origem:
        if pagina.rotation:
            pagina.remove_rotation()
        folha, area = _folha_anexo(destino, pagina.rect.width > pagina.rect.height)
        if pagina.get_contents():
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
                if caminho.suffix.lower() in FORMATOS_IMAGEM:
                    _adicionar_imagem(destino, caminho)
                else:
                    with _abrir_anexo(caminho) as origem:
                        _adicionar_paginas(destino, origem)
            except (OSError, ValueError, RuntimeError, Image.DecompressionBombError,
                    pymupdf.mupdf.FzErrorBase, subprocess.SubprocessError):
                # Se um arquivo falhar durante a leitura, substitui só as páginas dele pelo aviso.
                if destino.page_count > primeira_pagina:
                    destino.delete_pages(primeira_pagina, destino.page_count - 1)
                _pagina_indisponivel(destino, nome)
        return BytesIO(destino.tobytes(garbage=3, deflate=True))
