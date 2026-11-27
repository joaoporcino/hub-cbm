"""Testes do jira.py (e das seções do notas.md que os comandos /atividade, /jira-pull e /jira-sync usam).

Nenhum teste chama a rede: `requests` e o Cofre (`keyring`) são trocados por versões que falham se alguém
tentar usá-los, e a leitura do Jira é simulada em `buscar` e `issue`.

  python scripts/jira/test_jira.py     ou     python -m unittest discover -s scripts/jira -p "test_*.py"
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import jira  # noqa: E402


def sem_rede(*a, **k):
    raise AssertionError("teste tentou usar a rede ou o Cofre")


def saida(fn, *a, **k):
    buf = io.StringIO()
    with redirect_stdout(buf):
        fn(*a, **k)
    return buf.getvalue()


def issue_falsa(chave="GDP-1", resumo="Corrigir cadastro", status="Em andamento", sprint="Sprint 162", epico=None):
    f = {"summary": resumo, "status": {"name": status}, "assignee": {"displayName": "Dev"},
         "description": {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Texto"}]}]},
         jira.CAMPOS["sprint"]: [{"name": sprint, "state": "active"}] if sprint else []}
    if epico:
        f["parent"] = {"key": epico, "fields": {"summary": "Epico"}}
    return {"key": chave, "fields": f}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dados = Path(self.tmp.name)
        patches = [mock.patch.dict(os.environ, {"HUB_CBM_DADOS": str(self.dados)}),
                   mock.patch.object(jira, "ATIVA", self.dados / "registro" / "atividade-ativa.json"),
                   mock.patch.object(jira.requests, "get", sem_rede), mock.patch.object(jira.requests, "post", sem_rede),
                   mock.patch.object(jira.keyring, "get_password", sem_rede)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        (self.dados / "registro").mkdir(parents=True)

    def notas(self, chave="GDP-1", status="Em andamento", pasta="atividades/sprint-162", extra=""):
        p = self.dados / pasta / chave
        p.mkdir(parents=True)
        (p / "notas.md").write_text(
            f'---\nchave: {chave}\ntipo: atividade\nprojeto: sydle\ntitulo: "Titulo"\nstatus: {status}\n---\n\n# {chave}\n\n{extra}',
            encoding="utf-8")
        return p / "notas.md"


class TestAuxiliares(unittest.TestCase):
    def test_sprint_atual_prefere_a_ativa_e_extrai_o_numero(self):
        campos = {jira.CAMPOS["sprint"]: [{"name": "Sprint 161", "state": "closed"}, {"name": "Sprint 162", "state": "active"}]}
        self.assertEqual(jira.sprint_atual(campos), ("Sprint 162", "162"))
        campos = {jira.CAMPOS["sprint"]: [{"name": "Sprint 160", "state": "closed"}, {"name": "Sprint 161", "state": "closed"}]}
        self.assertEqual(jira.sprint_atual(campos)[1], "161")  # sem ativa: a última
        self.assertEqual(jira.sprint_atual({}), (None, None))

    def test_projeto_hub_por_epico_e_padrao(self):
        gdp = jira.JIRA["projetos"]["GDP"]
        for epico, esperado in gdp.get("projetoPorEpico", {}).items():
            self.assertEqual(jira.projeto_hub("GDP-1", {"parent": {"key": epico}}), esperado)
        self.assertEqual(jira.projeto_hub("GDP-1", {}), gdp["projetoPadrao"])

    def test_normalizar_horas(self):
        self.assertEqual(jira.normalizar_horas("1h 30m"), "1h 30m")
        self.assertEqual(jira.normalizar_horas("2H"), "2h")
        self.assertEqual(jira.normalizar_horas("45m"), "45m")
        self.assertEqual(jira.normalizar_horas("45"), "45m")
        with self.assertRaises(SystemExit):
            jira.normalizar_horas("muito")

    def test_adf_texto(self):
        adf = {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Linha"}]},
            {"type": "bulletList", "content": [{"type": "listItem", "content": [
                {"type": "paragraph", "content": [{"type": "text", "text": "item"}]}]}]}]}
        texto = jira.adf_texto(adf)
        self.assertIn("Linha", texto)
        self.assertIn("- item", texto)
        self.assertEqual(jira.adf_texto(None), "")

    def test_sem_comentarios_e_secao_vazia(self):
        self.assertEqual([l for l in jira.sem_comentarios(["<!-- a\nb -->", "x"]) if l.strip()], ["x"])
        secoes = [["", []], ["Verificação", ["", "<!-- ajuda -->", ""]]]
        self.assertTrue(jira.secao_vazia(secoes, "Verificação"))
        self.assertTrue(jira.secao_vazia(secoes, "Inexistente"))
        secoes[1][1].append("- teste rodado em DEV, ok")
        self.assertFalse(jira.secao_vazia(secoes, "Verificação"))


class TestNotas(Base):
    def test_ler_e_gravar_preservam_secoes(self):
        caminho = self.notas(extra="## Critérios de aceite\n\n- um critério (validador: X)\n\n## Verificação\n\n- DEV, ok\n")
        meta, secoes = jira.ler_notas(caminho)
        self.assertEqual(meta["chave"], "GDP-1")
        self.assertEqual(meta["titulo"], "Titulo")
        jira.gravar_notas(caminho, meta, secoes)
        texto = caminho.read_text(encoding="utf-8")
        self.assertIn("- um critério (validador: X)", texto)
        self.assertIn("## Verificação", texto)
        self.assertEqual(jira.ler_notas(caminho)[0], meta)

    def test_localizar_notas_em_atividades_e_chamados(self):
        a = self.notas("GDP-1")
        c = self.notas("GDAG-5", pasta="chamados")
        self.assertEqual(jira.localizar_notas("GDP-1"), a)
        self.assertEqual(jira.localizar_notas("GDAG-5"), c)
        self.assertIsNone(jira.localizar_notas("GDP-999"))

    def test_pasta_notas_por_sprint(self):
        self.assertEqual(jira.pasta_notas("GDP-1", "atividades", "162"), self.dados / "atividades" / "sprint-162" / "GDP-1")
        self.assertEqual(jira.pasta_notas("GDP-1", "atividades", None).parent.name, "sem-sprint")
        self.assertEqual(jira.pasta_notas("GDAG-1", "chamados", None), self.dados / "chamados" / "GDAG-1")


class TestAtividade(Base):
    def test_notas_novas_nascem_com_criterios_e_verificacao(self):  # P2
        with mock.patch.object(jira, "issue", return_value=issue_falsa()):
            saida(jira.atividade, "gdp-1")
        caminho = self.dados / "atividades" / "sprint-162" / "GDP-1" / "notas.md"
        meta, secoes = jira.ler_notas(caminho)
        titulos = [s[0] for s in secoes]
        for t in (jira.SECAO_CRITERIOS, jira.SECAO_VERIFICACAO, jira.SECAO_ATUALIZACAO):
            self.assertIn(t, titulos)
        self.assertEqual(meta["sprint"], "162")
        self.assertTrue(jira.secao_vazia(secoes, jira.SECAO_VERIFICACAO))  # só a ajuda em comentário
        self.assertTrue(json.loads(jira.ATIVA.read_text(encoding="utf-8"))["chave"] == "GDP-1")

    def test_chamado_tambem_nasce_com_as_secoes(self):
        f = issue_falsa("GDAG-7", sprint=None)
        f["fields"].update({jira.CAMPOS["descricaoAtendimento"]: "", jira.CAMPOS["impacto"]: None})
        for k in jira.CAMPOS["lgpd"].values():
            f["fields"][k] = None
        with mock.patch.object(jira, "issue", return_value=f):
            saida(jira.atividade, "GDAG-7")
        _, secoes = jira.ler_notas(self.dados / "chamados" / "GDAG-7" / "notas.md")
        self.assertIn(jira.SECAO_CRITERIOS, [s[0] for s in secoes])
        self.assertIn("Fechamento do chamado", [s[0] for s in secoes])

    def test_atividade_existente_nao_e_recriada_nem_chama_o_jira(self):
        caminho = self.notas("GDP-1", extra="conteudo meu\n")
        with mock.patch.object(jira, "issue", sem_rede):
            texto = saida(jira.atividade, "GDP-1")
        self.assertIn("Já existe", texto)
        self.assertIn("conteudo meu", caminho.read_text(encoding="utf-8"))

    def test_hub_local_tambem_traz_as_secoes(self):
        saida(jira.atividade, "HUB-TESTE")
        _, secoes = jira.ler_notas(self.dados / "atividades" / "avulsas" / "HUB-TESTE" / "notas.md")
        self.assertIn(jira.SECAO_VERIFICACAO, [s[0] for s in secoes])


class TestPull(Base):
    def test_pull_atualiza_cabecalho_e_preserva_criterios_e_verificacao(self):  # P2
        caminho = self.notas(extra="## Critérios de aceite\n\n- critério A (validador: X)\n\n"
                                   "## Verificação\n\n- DEV, 12/11, ok\n\n## Alterações registradas (automático)\n\n- linha\n")
        with mock.patch.object(jira, "issue", return_value=issue_falsa(status="Testando", resumo="Novo titulo")):
            texto = saida(jira.pull, "GDP-1")
        meta, secoes = jira.ler_notas(caminho)
        self.assertEqual((meta["status"], meta["titulo"]), ("Testando", "Novo titulo"))
        corpo = caminho.read_text(encoding="utf-8")
        for trecho in ("- critério A (validador: X)", "- DEV, 12/11, ok", "- linha", "## Critérios de aceite", "## Verificação"):
            self.assertIn(trecho, corpo)
        self.assertIn("status: Em andamento -> Testando", texto)

    def test_pull_sem_mudanca(self):
        self.notas()
        with mock.patch.object(jira, "issue", return_value=issue_falsa(resumo="Titulo")):
            texto = saida(jira.pull, "GDP-1")
        self.assertIn("responsavel: None -> Dev", texto)  # notas de teste sem responsavel/sprint: só esses mudam
        self.assertNotIn("titulo", texto)
        self.assertNotIn("status", texto)

    def test_pull_sem_notas_pede_o_comando(self):
        with self.assertRaises(SystemExit):
            jira.pull("GDP-404")


class TestPlano(Base):
    def plano(self, status, verificacao):
        extra = f"## Verificação\n\n{verificacao}\n\n## Atualização para o Jira\n\nStatus: {status}\nHoras: 1h\n\nTexto do comentário\n"
        self.notas(extra=extra)
        return json.loads(saida(jira.plano, "GDP-1"))

    def test_aviso_quando_verificacao_vazia_em_testando_ou_depois(self):  # P3
        for status in ("Testando", "Testando QA", "Em Homologação", "Sybox Produção", "Concluído"):
            with self.subTest(status=status):
                p = self.plano(status, jira.AJUDA_VERIFICACAO)
                self.assertEqual(len(p["avisos"]), 1)
                self.assertIn("Verificação", p["avisos"][0])
                self.assertEqual({a["acao"] for a in p["acoes"]}, {"transicao", "comentario", "horas"})  # não bloqueia
                self.tearDown()
                self.setUp()

    def test_sem_aviso_com_verificacao_preenchida_ou_status_anterior(self):  # P3
        self.assertEqual(self.plano("Testando", "- DEV, 12/11, ok")["avisos"], [])
        self.tearDown()
        self.setUp()
        self.assertEqual(self.plano("Em andamento", jira.AJUDA_VERIFICACAO)["avisos"], [])
        self.tearDown()
        self.setUp()
        self.assertEqual(self.plano("Impedimento", "")["avisos"], [])

    def test_status_fora_do_fluxo_e_comentario_e_horas(self):
        self.notas(extra="## Atualização para o Jira\n\nStatus: Inventado\n")
        with self.assertRaises(SystemExit):
            saida(jira.plano, "GDP-1")

    def test_plano_nao_escreve_no_jira_nem_no_notas(self):
        caminho = self.plano_arquivo = self.notas(extra="## Atualização para o Jira\n\nStatus: Testando\n\ncomentario\n")
        antes = caminho.read_bytes()
        saida(jira.plano, "GDP-1")
        self.assertEqual(caminho.read_bytes(), antes)

    def test_feito_move_para_o_historico(self):
        caminho = self.notas(extra="## Atualização para o Jira\n\nStatus: Testando\n\ncomentario\n")
        saida(jira.feito, "GDP-1")
        meta, secoes = jira.ler_notas(caminho)
        self.assertEqual(meta["status"], "Testando")
        self.assertFalse(jira.secao_vazia(secoes, jira.SECAO_HISTORICO))
        self.assertTrue(jira.secao_vazia(secoes, jira.SECAO_ATUALIZACAO))

    def test_pendentes_lista_so_quem_tem_atualizacao(self):
        self.notas("GDP-1", extra="## Atualização para o Jira\n\nStatus: Testando\n")
        self.notas("GDP-2", extra="## Atualização para o Jira\n\n<!-- so ajuda -->\n")
        texto = saida(jira.pendentes)
        self.assertIn("GDP-1", texto)
        self.assertNotIn("GDP-2", texto)


class TestListagens(Base):
    def itens(self):
        return [issue_falsa("GDP-1", "A", sprint="Sprint 161"), issue_falsa("GDP-2", "B", sprint="Sprint 162"),
                issue_falsa("GDP-3", "C", sprint=None), issue_falsa("GDP-4", "D", sprint="Sprint 162")]

    def test_filtro_por_sprint_e_ordem_decrescente(self):
        with mock.patch.object(jira, "buscar", return_value=self.itens()) as b:
            texto = saida(jira.atividades, False, "162")
        self.assertIn("sprint is not EMPTY", b.call_args[0][0])  # sprint escolhida inclui fechadas
        self.assertIn("GDP-2", texto)
        self.assertIn("GDP-4", texto)
        self.assertNotIn("GDP-1 ", texto)
        self.assertIn("2 atividade(s)", texto)

    def test_sem_sprint_ordena_pela_mais_nova_e_sem_sprint_por_ultimo(self):
        with mock.patch.object(jira, "buscar", return_value=self.itens()):
            texto = saida(jira.atividades, True, None)
        ordem = [texto.index(k) for k in ("GDP-2", "GDP-1", "GDP-3")]
        self.assertEqual(ordem, sorted(ordem))

    def test_jql_de_abertas_e_da_sprint_atual(self):
        with mock.patch.object(jira, "buscar", return_value=[]) as b:
            saida(jira.atividades, True, None)
            self.assertIn("statusCategory != Done", b.call_args[0][0])
            saida(jira.atividades, False, None)
            self.assertIn("openSprints()", b.call_args[0][0])

    def test_concluidas_base_do_retro(self):
        with mock.patch.object(jira, "buscar", return_value=[issue_falsa("GDP-9", "Pronta", "Concluído", "Sprint 160")]) as b:
            texto = saida(jira.concluidas, 30)
        self.assertIn("-30d", b.call_args[0][0])
        self.assertIn("GDP-9", texto)
        self.assertIn("160", texto)
        with mock.patch.object(jira, "buscar", return_value=[]):
            self.assertIn("Nenhuma", saida(jira.concluidas, 90))

    def test_chamados_fila_ou_meus(self):
        f = issue_falsa("GDAG-1", "Chamado", "Em aberto", None)
        f["fields"].update({"created": "2026-11-10T10:00:00.000-0300"})
        with mock.patch.object(jira, "buscar", return_value=[f]) as b:
            texto = saida(jira.chamados, True)
            self.assertEqual(b.call_args[0][0], jira.JIRA["projetos"]["GDAG"]["consultas"]["fila"])
            saida(jira.chamados, False)
            self.assertEqual(b.call_args[0][0], jira.JIRA["projetos"]["GDAG"]["consultas"]["meus"])
        self.assertIn("GDAG-1", texto)


class TestArgumentos(Base):
    def roda(self, *argv):
        with mock.patch.object(sys, "argv", ["jira.py", *argv]):
            jira.main()

    def test_atividades_recebe_abertas_e_sprint(self):
        with mock.patch.object(jira, "atividades") as m:
            self.roda("atividades", "--abertas", "--sprint", "162")
            m.assert_called_once_with(True, "162")
            m.reset_mock()
            self.roda("atividades")
            m.assert_called_once_with(False, None)

    def test_concluidas_dias_padrao_90(self):
        with mock.patch.object(jira, "concluidas") as m:
            self.roda("concluidas")
            m.assert_called_with(90)
            self.roda("concluidas", "--dias", "15")
            m.assert_called_with(15)

    def test_chave_ausente_usa_a_atividade_ativa(self):
        jira.ATIVA.write_text(json.dumps({"chave": "GDP-5"}), encoding="utf-8")
        with mock.patch.object(jira, "plano") as m:
            self.roda("plano")
            m.assert_called_once_with("GDP-5")

    def test_chave_ausente_sem_ativa_sai_com_mensagem(self):
        with self.assertRaises(SystemExit) as e:
            self.roda("pull")
        self.assertIn("Informe a chave", str(e.exception))

    def test_comando_invalido(self):
        with self.assertRaises(SystemExit):
            self.roda("naoexiste")

    def test_nenhum_teste_usa_a_rede(self):
        with self.assertRaises(AssertionError):
            jira.credencial()


if __name__ == "__main__":
    unittest.main()
