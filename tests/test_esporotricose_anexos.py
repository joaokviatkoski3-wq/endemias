import io
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from flask import Flask
from PIL import Image, ImageDraw
import pymupdf
from werkzeug.datastructures import FileStorage

from app_core import esporotricose_anexos_pdf
from blueprints.esporotricose import (
    AnexoImagemInvalida,
    _salvar_upload_anexo,
    _validar_upload_anexo,
    baixar_anexo_doente,
    baixar_todos_anexos_doente,
    miniatura_anexo_doente,
)


class EsporotricoseAnexosTests(unittest.TestCase):
    @staticmethod
    def _imagem_upload(formato, nome, modo="RGB"):
        stream = io.BytesIO()
        cor = (20, 80, 160, 120) if modo == "RGBA" else (20, 80, 160)
        imagem = Image.new(modo, (24, 18), cor)
        imagem.save(stream, format=formato)
        imagem.close()
        stream.seek(0)
        return FileStorage(stream=stream, filename=nome)

    def test_upload_guarda_as_imagens_originais_byte_a_byte(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            casos = [("PNG", "foto do animal.png", "RGBA"), ("JPEG", "foto.jfif", "RGB"),
                     ("WEBP", "documento.webp", "RGB")]
            for formato, nome, modo in casos:
                with self.subTest(nome=nome):
                    arquivo = self._imagem_upload(formato, nome, modo)
                    original = arquivo.stream.getvalue()
                    meta, erro = _validar_upload_anexo(arquivo)
                    self.assertEqual(erro, "")
                    anexo = _salvar_upload_anexo(arquivo, meta, Path(tmpdir))
                    self.assertEqual(anexo["mime_type"], f"image/{formato.lower()}")
                    self.assertEqual(anexo["nome_original"], nome)
                    self.assertEqual(anexo["caminho"].suffix, Path(nome).suffix)
                    self.assertEqual(anexo["caminho"].read_bytes(), original)

    def test_pdf_aproveita_jpeg_sem_recompressao_e_respeita_orientacao(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            caminho = Path(tmpdir) / "foto.jpg"
            with Image.new("RGB", (600, 400), "white") as foto:
                desenho = ImageDraw.Draw(foto)
                desenho.rectangle((0, 0, 290, 190), fill="red")
                desenho.rectangle((310, 0, 599, 190), fill="blue")
                desenho.rectangle((0, 210, 290, 399), fill="green")
                foto.getexif()[274] = 6
                foto.save(caminho, quality=96, exif=foto.getexif())
            with pymupdf.open() as ficha:
                ficha.new_page()
                combinado = esporotricose_anexos_pdf.adicionar_anexos(
                    io.BytesIO(ficha.tobytes()), [(caminho.name, caminho)],
                )
            with pymupdf.open(stream=combinado.getvalue(), filetype="pdf") as pdf:
                pagina = pdf[1]
                self.assertLess(pagina.rect.width, pagina.rect.height)
                xref, _, largura, altura, *_ = pagina.get_images()[0]
                self.assertEqual((largura, altura), (600, 400))
                self.assertEqual(pdf.xref_stream_raw(xref), caminho.read_bytes())
                caixa = pagina.get_image_rects(xref)[0]
                pix = pagina.get_pixmap()
                topo_direito = pix.pixel(int(caixa.x0 + caixa.width * 0.75), int(caixa.y0 + caixa.height * 0.25))
                self.assertGreater(topo_direito[0], 245)
                self.assertLess(topo_direito[1], 12)

    def test_miniatura_fica_separada_do_original(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            caminho = base / "foto.png"
            with Image.new("RGB", (1300, 900), "white") as imagem:
                imagem.save(caminho)
            original = caminho.read_bytes()
            item = {"nome_original": "foto.png", "caminho_rel": caminho.name, "mime_type": "image/png"}
            app = Flask(__name__)
            app.config.update(ANEXOS_DIR=str(base), DB_BACKEND="sqlite", DB_PATH=str(base / "teste.db"))
            with mock.patch("blueprints.esporotricose.esporotricose_core.obter_anexo_doente", return_value=item):
                with app.test_request_context("/download?inline=1"):
                    with baixar_anexo_doente.__wrapped__(1) as resposta:
                        resposta.direct_passthrough = False
                        self.assertEqual(resposta.mimetype, "image/png")
                        self.assertEqual(resposta.get_data(), original)
                with app.test_request_context("/miniatura"):
                    resposta = miniatura_anexo_doente.__wrapped__(1)
                    try:
                        resposta.direct_passthrough = False
                        self.assertEqual(resposta.mimetype, "image/webp")
                        with Image.open(io.BytesIO(resposta.get_data())) as previa:
                            self.assertEqual(previa.width, 480)
                    finally:
                        resposta.close()
            self.assertEqual(caminho.read_bytes(), original)

    def test_ficha_preserva_os_pixels_de_png_e_webp(self):
        with tempfile.TemporaryDirectory() as tmpdir, Image.new("RGB", (18, 12), "white") as imagem:
            for x in range(imagem.width):
                imagem.putpixel((x, 3), (14 * x, 30, 200))
            caminhos = [Path(tmpdir) / "foto.png", Path(tmpdir) / "foto.webp"]
            for caminho in caminhos:
                imagem.save(caminho, lossless=True)
            with pymupdf.open() as ficha:
                ficha.new_page()
                combinado = esporotricose_anexos_pdf.adicionar_anexos(
                    io.BytesIO(ficha.tobytes()), [(caminho.name, caminho) for caminho in caminhos],
                )
            with pymupdf.open(stream=combinado.getvalue(), filetype="pdf") as pdf:
                for pagina in (pdf[1], pdf[2]):
                    xref = pagina.get_images()[0][0]
                    with Image.open(io.BytesIO(pdf.extract_image(xref)["image"])) as incorporada:
                        self.assertEqual(incorporada.size, imagem.size)
                        self.assertEqual(incorporada.tobytes(), imagem.tobytes())

    def test_pdf_enviado_permanece_inalterado(self):
        conteudo = b"%PDF-1.4\nconteudo de teste\n%%EOF"
        arquivo = FileStorage(stream=io.BytesIO(conteudo), filename="receita.pdf")
        meta, erro = _validar_upload_anexo(arquivo)
        self.assertEqual(erro, "")

        with tempfile.TemporaryDirectory() as tmpdir:
            anexo = _salvar_upload_anexo(arquivo, meta, Path(tmpdir))
            self.assertEqual(anexo["nome_original"], "receita.pdf")
            self.assertEqual(anexo["mime_type"], "application/pdf")
            self.assertEqual(anexo["caminho"].read_bytes(), conteudo)

    def test_imagem_corrompida_e_rejeitada_sem_deixar_arquivo(self):
        arquivo = FileStorage(stream=io.BytesIO(b"nao e uma imagem"), filename="foto.jpeg")
        meta, erro = _validar_upload_anexo(arquivo)
        self.assertEqual(erro, "")

        with tempfile.TemporaryDirectory() as tmpdir:
            with self.assertRaises(AnexoImagemInvalida):
                _salvar_upload_anexo(arquivo, meta, Path(tmpdir))
            self.assertEqual(list(Path(tmpdir).iterdir()), [])

    def test_download_aceita_linha_sqlite_e_entrega_pdf(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            db_path = base / "teste.db"
            anexos_dir = base / "anexos"
            arquivo_pdf = anexos_dir / "esporotricose_doentes" / "000001" / "anexo.pdf"
            arquivo_pdf.parent.mkdir(parents=True)
            conteudo = b"%PDF-1.4\nteste\n%%EOF"
            arquivo_pdf.write_bytes(conteudo)

            conn = sqlite3.connect(db_path)
            try:
                conn.execute(
                    """CREATE TABLE esporotricose_doentes_anexos (
                           id_anexo INTEGER PRIMARY KEY,
                           nome_original TEXT,
                           caminho_rel TEXT,
                           mime_type TEXT
                       )"""
                )
                conn.execute(
                    """INSERT INTO esporotricose_doentes_anexos
                       (id_anexo, nome_original, caminho_rel, mime_type)
                       VALUES (1, 'anexo.pdf', 'esporotricose_doentes/000001/anexo.pdf', 'application/pdf')"""
                )
                conn.commit()
            finally:
                conn.close()

            app = Flask(__name__)
            app.config.update(DB_PATH=str(db_path), ANEXOS_DIR=str(anexos_dir))
            with app.test_request_context("/download?inline=1"):
                resposta = baixar_anexo_doente.__wrapped__(1)
                try:
                    resposta.direct_passthrough = False
                    self.assertEqual(resposta.status_code, 200)
                    self.assertEqual(resposta.mimetype, "application/pdf")
                    self.assertEqual(resposta.get_data(), conteudo)
                finally:
                    resposta.close()

    def test_baixar_todos_gera_zip_com_os_anexos(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            base = Path(tmpdir)
            anexos_dir = base / "anexos"
            arquivo = anexos_dir / "esporotricose_doentes" / "000007" / "receita.pdf"
            arquivo.parent.mkdir(parents=True)
            conteudo = b"%PDF-1.4\nteste\n%%EOF"
            arquivo.write_bytes(conteudo)
            caminho_rel = arquivo.relative_to(anexos_dir).as_posix()
            animal = {"anexos": [
                {"caminho_rel": caminho_rel, "nome_original": "receita.pdf"},
                {"caminho_rel": caminho_rel, "nome_original": "receita.pdf"},
            ]}

            app = Flask(__name__)
            app.config.update(ANEXOS_DIR=str(anexos_dir),
                              DB_BACKEND="sqlite",
                              DB_PATH=str(base / "teste.db"))
            with mock.patch(
                "blueprints.esporotricose.esporotricose_core.obter_doente",
                return_value=animal,
            ):
                with app.test_request_context("/"):
                    resposta = baixar_todos_anexos_doente.__wrapped__(7)
                    try:
                        resposta.direct_passthrough = False
                        self.assertEqual(resposta.status_code, 200)
                        self.assertEqual(resposta.mimetype, "application/zip")
                        dados = resposta.get_data()
                        zf = zipfile.ZipFile(io.BytesIO(dados))
                        # nomes duplicados devem virar arquivos distintos no zip
                        self.assertIn("receita.pdf", zf.namelist())
                        self.assertIn("receita_2.pdf", zf.namelist())
                        self.assertEqual(zf.read("receita.pdf"), conteudo)
                        zf.close()
                    finally:
                        resposta.close()

    def test_baixar_todos_sem_anexos_retorna_erro(self):
        app = Flask(__name__)
        app.config.update(ANEXOS_DIR=str(Path(tempfile.mkdtemp())),
                          DB_BACKEND="sqlite",
                          DB_PATH=str(Path(tempfile.mkdtemp()) / "teste.db"))
        with mock.patch(
            "blueprints.esporotricose.esporotricose_core.obter_doente",
            return_value={"anexos": []},
        ):
            with app.test_request_context("/"):
                resultado = baixar_todos_anexos_doente.__wrapped__(7)
                if isinstance(resultado, tuple):
                    resposta, status = resultado
                else:
                    resposta, status = resultado, resultado.status_code
                try:
                    self.assertEqual(status, 404)
                finally:
                    resposta.close()


if __name__ == "__main__":
    unittest.main()
