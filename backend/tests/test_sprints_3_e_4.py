import os
import unittest
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth import criar_token
from app.database import connect, migrate
from app.importacoes import LIMITE_ARQUIVO
from app.main import app
from app.prazos import processar_avisos


class SprintsFinaisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.getenv("POSTGRES_DB", "").endswith("_test"):
            raise RuntimeError("Use um banco com sufixo _test.")
        migrate()

    def setUp(self):
        self.client = TestClient(app)
        self.ids = []
        self.addCleanup(self.limpar)
        with connect() as conexao:
            for numero in (1, 2):
                id = conexao.execute(
                    """INSERT INTO public.dados_pessoal (nome, cpf, numero_telefone, email, senha)
                       VALUES ('Teste', %s, %s, %s, %s) RETURNING id_dadopessoal""",
                    (f"8039000000{numero}", f"4780390000{numero}", f"teste{numero}@sprint.example.com",
                     "$2a$12$R9h/cIPz0gi.URNNX3kh2OPST9/PgBkqquzi.Ss7KIUgO2t0jWMUW"),
                ).fetchone()[0]
                self.ids.append(id)
        self.a, self.b = [{"Authorization": f"Bearer {criar_token(id)}"} for id in self.ids]

    def limpar(self):
        with connect() as conexao:
            for tabela, coluna in (("tabela_gastos", "id_dadospessoal"), ("recorrencias", "usuario_id"),
                                   ("entradas", "usuario_id"), ("dados_pessoal", "id_dadopessoal")):
                conexao.execute(f"DELETE FROM public.{tabela} WHERE {coluna} = ANY(%s)", (self.ids,))

    def post(self, rota, corpo, headers=None):
        resposta = self.client.post(rota, json=corpo, headers=headers or self.a)
        self.assertEqual(resposta.status_code, 201, resposta.text)
        return resposta.json()

    def importar(self, nome, arquivo, headers=None):
        return self.client.post("/gastos/importar", params={"arquivo": nome}, content=arquivo, headers=headers or self.a)

    def test_importacao_relatorio_e_isolamento(self):
        manual = {
            "data": "2096-01-05", "descricao": "Mercado", "valor": "20.10",
            "categoria": "Comida", "vencimento": "2096-02-20",
        }
        self.post("/gastos", manual)
        entrada = self.post("/entradas", {"data": "2096-01-01", "descricao": "Salário", "valor": "100.35"})
        self.post("/recorrencias", {
            "descricao": "Serviço", "valor": "7.99", "categoria": "Serviços", "primeiro_vencimento": "2096-01-31",
        })
        csv = "data;descrição;valor\n05/01/2096;Já lançado;20,10\n06/01/2096;Café;3,11\n".encode()
        self.assertEqual(self.importar("gastos.CSV", csv).json(), {"importados": 1, "duplicados": 1, "ignorados": 0})
        self.assertEqual(self.importar("gastos.csv", csv).json(), {"importados": 0, "duplicados": 2, "ignorados": 0})
        ofx = b"""OFXHEADER:100
<OFX><BANKTRANLIST>
<STMTTRN><DTPOSTED>20960107000000[-3:BRT]<TRNAMT>-4.50<FITID>1<NAME>Lanche &amp; cafe</STMTTRN>
<STMTTRN><DTPOSTED>20960108<TRNAMT>200.00<FITID>2<NAME>Credito</STMTTRN>
</BANKTRANLIST></OFX>"""
        self.assertEqual(self.importar("gastos.ofx", ofx).json(), {"importados": 1, "duplicados": 0, "ignorados": 1})
        self.assertEqual(self.importar("gastos.ofx", ofx).json(), {"importados": 0, "duplicados": 1, "ignorados": 1})
        self.assertEqual(self.importar("outro.csv", csv, self.b).json()["importados"], 2)

        resumo = self.client.get("/resumo?mes=2096-01", headers=self.a).json()
        self.assertEqual((resumo["entradas"], resumo["gastos"], resumo["saldo"]), ("100.35", "35.70", "64.65"))
        self.assertEqual(resumo["categorias"], [
            {"categoria": "Comida", "total": "20.10"},
            {"categoria": "Serviços", "total": "7.99"},
            {"categoria": "Outros", "total": "7.61"},
        ])
        self.assertEqual(len(resumo["historico"]), 12)
        gastos = self.client.get("/gastos?limite=2&deslocamento=1", headers=self.a).json()
        self.assertEqual(len(gastos), 2)
        self.assertEqual(gastos[0]["descricao"], "Lanche & cafe")
        self.assertEqual(self.client.get(f"/gastos/{gastos[0]['id']}", headers=self.b).status_code, 404)
        self.assertEqual(self.client.delete(f"/gastos/{gastos[0]['id']}", headers=self.a).status_code, 204)
        novo = self.client.get("/resumo?mes=2096-01", headers=self.a).json()
        self.assertEqual(novo["saldo"], "69.15")
        self.assertEqual(self.client.get("/resumo?mes=2096-02", headers=self.a).json()["saldo"], "0.00")
        self.assertEqual(self.client.get("/resumo?mes=2096-01", headers=self.b).json()["saldo"], "-23.21")
        rota = f"/entradas/{entrada['id']}"
        alteracao = {**entrada, "valor": "130.35"}
        self.assertEqual(self.client.put(rota, headers=self.b, json=alteracao).status_code, 404)
        self.assertEqual(self.client.delete(rota, headers=self.b).status_code, 404)
        self.assertEqual(self.client.put(rota, headers=self.a, json=alteracao).status_code, 200)
        self.assertEqual(self.client.get("/resumo?mes=2096-01", headers=self.a).json()["saldo"], "99.15")
        self.assertEqual(self.client.delete(rota, headers=self.a).status_code, 204)
        self.assertEqual(self.client.get("/resumo?mes=2096-01", headers=self.a).json()["saldo"], "-31.20")

    def test_importacao_invalida_e_limite_sao_atomicos(self):
        for nome, conteudo in (
            ("arquivo.exe", b"nao permitido"),
            ("gastos.csv", b"data,descricao,valor\n2096-01-01,Valido,10.00\n2096-01-32,Invalido,20.00"),
            ("gastos.csv", b"data,descricao,valor\n2096-01-01,Invalido,10.001"),
            ("gastos.ofx", b"<OFX><BANKTRANLIST><STMTTRN><TRNAMT>-1.00</BANKTRANLIST></OFX>"),
        ):
            resposta = self.importar(nome, conteudo)
            self.assertEqual(resposta.status_code, 422, resposta.text)
        self.assertEqual(self.importar("gastos.csv", b"x" * (LIMITE_ARQUIVO + 1)).status_code, 413)
        self.assertEqual(self.client.get("/gastos", headers=self.a).json(), [])
        self.assertEqual(self.client.post("/gastos/importar?arquivo=gastos.csv", content=b"").status_code, 401)

    def test_agenda_e_avisos_respeitam_a_preferencia_e_o_usuario(self):
        rota = "/preferencias/avisos"
        for endpoint in (rota, "/agenda?mes=2096-02", "/avisos", "/resumo?mes=2096-01"):
            self.assertEqual(self.client.get(endpoint).status_code, 401)
        self.assertEqual(self.client.get(rota, headers=self.a).json(), {"antecedencia_dias": 3})
        for dias in (2, 2.9, 3.5, True, "7"):
            self.assertEqual(self.client.put(rota, headers=self.a, json={"antecedencia_dias": dias}).status_code, 422)
        gasto = {"data": "2095-12-29", "descricao": "Energia", "valor": "50", "vencimento": "2096-01-03"}
        energia = self.post("/gastos", gasto)
        self.post("/gastos", {"data": "2096-02-01", "descricao": "Sem vencimento", "valor": "1"})
        self.post("/recorrencias", {
            "descricao": "Mensalidade", "valor": "10", "categoria": "Outros", "primeiro_vencimento": "2096-01-31",
        })
        self.assertEqual(self.client.get("/agenda?mes=2096-02", headers=self.a).json()[0]["vencimento"], "2096-02-29")
        self.assertEqual(self.client.get("/agenda?mes=2096-02", headers=self.b).json(), [])

        def processar(instante):
            with connect() as conexao:
                return processar_avisos(conexao, instante)

        def data_programada():
            with connect() as conexao:
                return conexao.execute(
                    "SELECT programado_para FROM public.avisos_vencimento WHERE gasto_id = %s",
                    (energia["id"],),
                ).fetchone()[0]

        self.assertEqual(processar(datetime(2095, 12, 29, tzinfo=timezone.utc)), 0)
        self.assertEqual(data_programada(), datetime(2095, 12, 31, 3, tzinfo=timezone.utc))
        self.assertEqual(self.client.put(rota, headers=self.a, json={"antecedencia_dias": 7}).status_code, 200)
        self.assertEqual(self.client.get(rota, headers=self.b).json(), {"antecedencia_dias": 3})
        self.assertEqual(processar(datetime(2095, 12, 26, tzinfo=timezone.utc)), 0)
        self.assertEqual(data_programada(), datetime(2095, 12, 27, 3, tzinfo=timezone.utc))
        resposta = self.client.put(f"/gastos/{energia['id']}", headers=self.a, json={**gasto, "vencimento": "2096-01-04"})
        self.assertEqual(resposta.status_code, 200)
        instante = datetime(2095, 12, 28, 3, tzinfo=timezone.utc)
        self.assertEqual(processar(instante), 1)
        self.assertEqual(processar(instante), 0)
        self.assertEqual(data_programada(), instante)
        self.assertEqual(len(self.client.get("/avisos", headers=self.a).json()), 1)
        self.assertEqual(self.client.get("/avisos", headers=self.b).json(), [])
