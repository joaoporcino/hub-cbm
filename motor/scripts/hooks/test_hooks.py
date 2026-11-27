"""Testes dos hooks do hub (só stdlib). Tudo roda em diretório temporário.

  python -I -m unittest discover -s scripts/hooks -p test_hooks.py   (a partir da raiz do hub)
"""

import hashlib
import importlib
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
RAIZ = Path(__file__).resolve().parents[2]
for _p in ("lib", "jira", "mcp-metricas"):
    sys.path.insert(0, str(RAIZ / "scripts" / _p))

import exigir_atividade  # noqa: E402
import hubdados  # noqa: E402
import medir_tempo  # noqa: E402
import registrar_sydle  # noqa: E402
import vincular_sessao  # noqa: E402


def linhas(caminho):
    p = Path(caminho)
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hub = Path(self.tmp.name)
        reg = self.hub / ".claude" / "registro"
        self.sessoes = reg / "sessoes.jsonl"
        self.agentes = reg / "agentes.jsonl"
        self.log = reg / "hooks-erros.log"
        self.salvos = []
        for mod, nome, valor in [
            (vincular_sessao, "HUB", self.hub), (vincular_sessao, "REGISTRO", self.sessoes),
            (registrar_sydle, "HUB", self.hub), (registrar_sydle, "REGISTRO", self.sessoes),
            (registrar_sydle, "AGENTES", self.agentes), (registrar_sydle, "LOG_ERROS", self.log),
            (registrar_sydle, "DRAFTS", reg / "drafts.jsonl")]:
            self.salvos.append((mod, nome, getattr(mod, nome)))
            setattr(mod, nome, valor)
        self.addCleanup(self.restaurar)

    def restaurar(self):
        for mod, nome, valor in self.salvos:
            setattr(mod, nome, valor)

    def notas(self, chave, pasta="atividades/sprint-1"):
        p = self.hub / pasta / chave
        p.mkdir(parents=True)
        (p / "notas.md").write_text(f"---\nchave: {chave}\n---\n\n# {chave}\n", encoding="utf-8")
        return p / "notas.md"

    def hook(self, modulo, evento):
        antigo = sys.stdin
        sys.stdin = io.StringIO(evento if isinstance(evento, str) else json.dumps(evento))
        try:
            modulo()
        finally:
            sys.stdin = antigo

    def prompt(self, sessao, texto):
        self.hook(vincular_sessao.modo_hook, {"session_id": sessao, "prompt": texto, "cwd": "/hub"})


class TestVinculo(Base):
    def test_a_b_a_termina_em_a(self):  # B1
        for chave in ("GDP-1", "GDP-2", "GDP-1", "GDP-1"):
            self.prompt("s1", f"/atividade {chave}")
        self.assertEqual(registrar_sydle.chave_da_sessao("s1"), "GDP-1")
        self.assertEqual(len(linhas(self.sessoes)), 3)  # a repetição final não grava

    def test_gestao_ignora_executar_mas_atividade_troca(self):  # B2a
        self.prompt("s1", "/atividade GESTAO-X")
        self.prompt("s1", "/executar GDP-1 faça algo")
        self.assertEqual(registrar_sydle.chave_da_sessao("s1"), "GESTAO-X")
        self.prompt("s1", "/atividade GDP-1")
        self.assertEqual(registrar_sydle.chave_da_sessao("s1"), "GDP-1")


class TestRegistro(Base):
    def evento(self, nome, entrada, **extra):
        return {"session_id": "s1", "tool_name": f"mcp__sydle-dev__{nome}", "tool_input": entrada,
                "tool_response": "ok", **extra}

    def test_e_leitura(self):  # B3
        self.notas("GDP-1")
        self.prompt("s1", "/atividade GDP-1")
        self.hook(registrar_sydle.main, self.evento("sydle_execute_method", {"method": "_get"}))
        self.hook(registrar_sydle.main, self.evento("sydle_draft", {"action": "inspect"}))
        self.assertEqual(linhas(self.hub / "atividades/sprint-1/GDP-1/pegada.jsonl"), [])
        self.hook(registrar_sydle.main, self.evento("sydle_draft", {"action": "patch", "classId": "abc"}))
        peg = linhas(self.hub / "atividades/sprint-1/GDP-1/pegada.jsonl")
        self.assertEqual(len(peg), 1)
        self.assertEqual(peg[0]["action"], "patch")
        self.assertTrue(exigir_atividade.e_leitura("sydle_draft", {"action": "inspect"}))

    def test_escritas_simultaneas_nao_perdem_linha(self):  # B4a
        notas = self.notas("GDP-1")
        n = 12
        ts = [threading.Thread(target=registrar_sydle.anexar_linha_notas, args=(notas, f"- linha {i}"))
              for i in range(n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        texto = notas.read_text(encoding="utf-8")
        for i in range(n):
            self.assertIn(f"- linha {i}\n", texto)
        self.assertEqual(texto.count(registrar_sydle.SECAO), 1)

    def test_agente_resolve_chave_pelo_prompt(self):  # B2b, B5
        self.notas("GDP-1")
        self.notas("GDP-7")
        self.prompt("s1", "/atividade GDP-1")
        transcript = self.hub / "proj" / "s1.jsonl"
        sub = transcript.parent / "s1" / "subagents"
        sub.mkdir(parents=True)

        def agent(id_agent, tool_use, prompt):
            (sub / f"agent-{id_agent}.meta.json").write_text(json.dumps({"toolUseId": tool_use}), encoding="utf-8")
            return {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": tool_use, "name": "Agent", "input": {"prompt": prompt}}]}}

        transcript.write_text("\n".join(json.dumps(x) for x in [
            agent("a1", "toolu_1", "Trabalhe na atividade GDP-7 no sydle"),
            agent("a2", "toolu_2", "Faça algo sem chave")]) + "\n", encoding="utf-8")
        ev = lambda a: self.evento("sydle_draft", {"action": "patch"}, agent_id=a, agent_type="sydle",
                                   transcript_path=str(transcript))
        self.hook(registrar_sydle.main, ev("a1"))
        self.hook(registrar_sydle.main, ev("a2"))
        p7 = linhas(self.hub / "atividades/sprint-1/GDP-7/pegada.jsonl")
        p1 = linhas(self.hub / "atividades/sprint-1/GDP-1/pegada.jsonl")
        self.assertEqual((p7[0]["chave"], p7[0]["agent_id"], p7[0]["agent_type"]), ("GDP-7", "a1", "sydle"))
        self.assertNotIn("sem_item", p7[0])
        self.assertTrue(p1[0]["sem_item"])
        self.assertEqual(p1[0]["chave"], "GDP-1")
        cache = linhas(self.agentes)
        self.assertEqual([(c["agent_id"], c["chave"]) for c in cache], [("a1", "GDP-7"), ("a2", None)])
        transcript.unlink()  # segunda chamada vem do cache, sem reler a transcrição
        self.hook(registrar_sydle.main, ev("a1"))
        self.assertEqual(len(linhas(self.agentes)), 2)
        self.assertEqual(len(linhas(self.hub / "atividades/sprint-1/GDP-7/pegada.jsonl")), 2)


class TestTempo(Base):
    def setUp(self):
        super().setUp()
        self.tempo = self.hub / ".claude" / "registro" / "tempo.json"
        for nome, valor in [("HUB", self.hub), ("TEMPO", self.tempo)]:
            self.salvos.append((medir_tempo, nome, getattr(medir_tempo, nome)))
            setattr(medir_tempo, nome, valor)
        self.salvos.append((registrar_sydle, "LOG_ERROS", registrar_sydle.LOG_ERROS))

    def t(self, minutos, segundos=0):
        return datetime(2026, 11, 4, 9, 0, 0) + timedelta(minutes=minutos, seconds=segundos)

    def dados(self):
        return json.loads(self.tempo.read_text(encoding="utf-8"))

    def test_turno_soma_e_ociosidade_nao(self):
        medir_tempo.registrar("prompt", "s1", "GDP-1", self.t(0))
        medir_tempo.registrar("stop", "s1", "GDP-1", self.t(3))
        medir_tempo.registrar("prompt", "s1", "GDP-1", self.t(60))  # 57 min parado: não conta
        medir_tempo.registrar("stop", "s1", "GDP-1", self.t(62))
        e = self.dados()["s1"]
        self.assertEqual((e["ativo_segundos"], e["turnos"], e["chave"]), (300, 2, "GDP-1"))
        self.assertEqual((e["primeira"], e["ultima"]), (self.t(0).isoformat(), self.t(62).isoformat()))

    def test_turno_longo_conta_inteiro_e_stop_solto_respeita_teto(self):
        medir_tempo.registrar("prompt", "s1", "GDP-1", self.t(0))
        medir_tempo.registrar("stop", "s1", "GDP-1", self.t(25))  # agente trabalhou 25 min
        medir_tempo.registrar("stop", "s1", "GDP-1", self.t(30))  # stop sem turno, 5 min < teto
        medir_tempo.registrar("stop", "s1", "GDP-1", self.t(90))  # 60 min > teto: não conta
        self.assertEqual(self.dados()["s1"]["ativo_segundos"], 30 * 60)

    def test_turno_interrompido_conta_ate_o_teto(self):
        medir_tempo.registrar("prompt", "s1", "GDP-1", self.t(0))
        medir_tempo.registrar("prompt", "s1", "GDP-1", self.t(40))  # sem Stop no meio
        self.assertEqual(self.dados()["s1"]["ativo_segundos"], medir_tempo.TETO_OCIOSIDADE)

    def test_duas_sessoes_mesma_chave_esforco_soma_duracao_une(self):
        for s, ini, fim in (("s1", 0, 30), ("s2", 10, 50)):
            medir_tempo.registrar("prompt", s, "GDP-1", self.t(ini))
            medir_tempo.registrar("stop", s, "GDP-1", self.t(fim))
        r = medir_tempo.resumo("GDP-1")["GDP-1"]
        self.assertEqual(r["esforco_segundos"], 70 * 60)  # 30 + 40
        self.assertEqual(r["duracao_segundos"], 50 * 60)  # união [0,30] e [10,50]
        self.assertEqual(r["sessoes"], 2)

    def test_sessao_sem_vinculo_e_chave_chega_depois(self):
        medir_tempo.registrar("prompt", "s1", None, self.t(0))
        self.assertIsNone(self.dados()["s1"]["chave"])
        self.assertIn("SEM-ATIVIDADE", medir_tempo.resumo())
        medir_tempo.registrar("stop", "s1", "GDP-2", self.t(2))
        self.assertEqual(self.dados()["s1"]["chave"], "GDP-2")

    def test_hook_le_evento_e_ignora_outros(self):
        self.notas("GDP-1")
        self.prompt("s1", "/atividade GDP-1")
        self.hook(medir_tempo.main, {"session_id": "s1", "hook_event_name": "UserPromptSubmit"})
        self.hook(medir_tempo.main, {"session_id": "s1", "hook_event_name": "PreToolUse"})
        self.hook(medir_tempo.main, {"session_id": "s1", "hook_event_name": "Stop"})
        e = self.dados()["s1"]
        self.assertEqual((e["turnos"], e["chave"], e["inicio_turno"]), (1, "GDP-1", None))

    def test_gravacoes_simultaneas_nao_perdem_sessao(self):
        ts = [threading.Thread(target=medir_tempo.registrar, args=("prompt", f"s{i}", "GDP-1", self.t(i)))
              for i in range(10)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(self.dados()), 10)


class TestErros(Base):
    def test_excecao_vai_para_log_e_nao_propaga(self):  # B4b
        for modulo in (registrar_sydle.main, vincular_sessao.modo_hook, exigir_atividade.main):
            self.hook(modulo, "{json quebrado")
        regs = self.log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(regs), 3)
        self.assertEqual([r.split("\t")[1] for r in regs],
                         ["registrar_sydle", "vincular_sessao", "exigir_atividade"])
        self.assertTrue(all(r.split("\t")[2] == "JSONDecodeError" for r in regs))


# --- separação motor/dados (hubdados) ------------------------------------------------------------

MODULOS = ("registrar_sydle", "vincular_sessao", "medir_tempo")


def assinatura(caminho):
    p = Path(caminho)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


class BaseDados(unittest.TestCase):
    """Isola as variáveis de ambiente do hubdados e recarrega os módulos (constantes calculadas no import)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dados = Path(self.tmp.name) / "dados"
        antigo = {k: os.environ.get(k) for k in ("HUB_CBM_DADOS", "HUB_CBM_CONFIG")}
        self.addCleanup(self.restaurar_env, antigo)
        os.environ.pop("HUB_CBM_DADOS", None)
        os.environ["HUB_CBM_CONFIG"] = str(Path(self.tmp.name) / "inexistente.json")
        self.real = RAIZ / ".claude" / "registro" / "sessoes.jsonl"
        self.antes = assinatura(self.real)

    def restaurar_env(self, antigo):
        for k, v in antigo.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.recarregar()

    def recarregar(self):
        for nome in MODULOS:
            importlib.reload(sys.modules[nome])

    def hook(self, modulo, evento):
        antigo = sys.stdin
        sys.stdin = io.StringIO(json.dumps(evento))
        try:
            modulo()
        finally:
            sys.stdin = antigo

    def fluxo_separado(self):
        """Cria a notas de GDP-1 em <dados>, vincula a sessão e registra uma escrita."""
        pasta = self.dados / "atividades" / "sprint-1" / "GDP-1"
        pasta.mkdir(parents=True)
        (pasta / "notas.md").write_text("---\nchave: GDP-1\n---\n\n# GDP-1\n", encoding="utf-8")
        self.recarregar()
        self.assertEqual(vincular_sessao.REGISTRO, self.dados / "registro" / "sessoes.jsonl")
        self.hook(vincular_sessao.modo_hook, {"session_id": "sessao-1", "prompt": "/atividade GDP-1", "cwd": "x"})
        self.hook(registrar_sydle.main, {"session_id": "sessao-1", "tool_name": "mcp__sydle-dev__sydle_draft",
                                         "tool_input": {"action": "patch", "classId": "abc"}, "tool_response": "ok"})
        return pasta

    def confere_separado(self, pasta):
        reg = self.dados / "registro"
        self.assertEqual(len(linhas(reg / "sessoes.jsonl")), 1)
        self.assertEqual(len(linhas(pasta / "pegada.jsonl")), 1)
        self.assertIn("sydle_draft", (pasta / "notas.md").read_text(encoding="utf-8"))
        self.assertEqual(assinatura(self.real), self.antes)  # o hub real não mudou


class TestLegado(BaseDados):
    def test_sem_config_usa_leiaute_atual(self):
        self.assertIsNone(hubdados.dados_dir())
        self.assertEqual(hubdados.registro_dir(), hubdados.HUB / ".claude" / "registro")
        self.assertEqual(hubdados.atividades_dir(), hubdados.HUB / "atividades")
        self.assertEqual(hubdados.chamados_dir(), hubdados.HUB / "chamados")
        self.assertEqual(hubdados.arquivo_atividade_ativa(), hubdados.HUB / ".claude" / "atividade-ativa.json")

    def test_config_invalida_e_tolerada(self):
        ruim = Path(self.tmp.name) / "ruim.json"
        ruim.write_text("{quebrado", encoding="utf-8")
        os.environ["HUB_CBM_CONFIG"] = str(ruim)
        self.assertEqual(hubdados.config(), {})


class TestSeparado(BaseDados):
    def test_variavel_de_ambiente(self):
        os.environ["HUB_CBM_DADOS"] = str(self.dados)
        self.assertEqual(hubdados.registro_dir(), self.dados / "registro")
        self.assertEqual(hubdados.atividades_dir(), self.dados / "atividades")
        self.confere_separado(self.fluxo_separado())

    def test_config_por_arquivo(self):
        cfg = Path(self.tmp.name) / "config.json"
        cfg.write_text(json.dumps({"dados": str(self.dados)}), encoding="utf-8")
        os.environ["HUB_CBM_CONFIG"] = str(cfg)
        self.assertEqual(hubdados.dados_dir(), self.dados)
        self.confere_separado(self.fluxo_separado())

    def test_agentes_e_log_vao_para_registro_de_dados(self):
        os.environ["HUB_CBM_DADOS"] = str(self.dados)
        self.recarregar()
        self.assertEqual(registrar_sydle.AGENTES, self.dados / "registro" / "agentes.jsonl")
        self.assertEqual(registrar_sydle.LOG_ERROS, self.dados / "registro" / "hooks-erros.log")
        self.assertEqual(medir_tempo.TEMPO, self.dados / "registro" / "tempo.json")

    def test_jira_resolve_caminhos_em_dados(self):
        os.environ["HUB_CBM_DADOS"] = str(self.dados)
        if "jira" not in (hubdados.config_do_hub() or hubdados.config()):  # sem config na maquina: usa uma de mentira
            cfg = Path(self.tmp.name) / "config-jira.json"
            cfg.write_text(json.dumps({"jira": {"cloudId": "x", "campos": {}}}), encoding="utf-8")
            os.environ["HUB_CBM_CONFIG"] = str(cfg)
        import jira
        self.assertEqual(jira.pasta_notas("GDP-1", "atividades", 9), self.dados / "atividades" / "sprint-9" / "GDP-1")
        self.assertEqual(jira.pasta_notas("GDAG-1", "chamados", None), self.dados / "chamados" / "GDAG-1")
        pasta = self.dados / "chamados" / "GDAG-1"
        pasta.mkdir(parents=True)
        (pasta / "notas.md").write_text("x", encoding="utf-8")
        self.assertEqual(jira.localizar_notas("GDAG-1"), pasta / "notas.md")
        self.assertIsNone(jira.localizar_notas("GDP-999"))

    def test_relatorio_le_registro_de_dados(self):
        os.environ["HUB_CBM_DADOS"] = str(self.dados)
        reg = self.dados / "registro"
        reg.mkdir(parents=True)
        (reg / "sessoes.jsonl").write_text(json.dumps(
            {"ts": "2026-11-04T09:00:00", "sessao": "sessao-1", "chave": "GDP-1", "origem": "comando"}) + "\n",
            encoding="utf-8")
        import relatorio
        self.addCleanup(importlib.reload, relatorio)
        importlib.reload(relatorio)
        self.assertEqual(list(relatorio.ler_registro()), ["sessao-1"])
        self.assertEqual(relatorio.ler_registro()["sessao-1"][1], ["GDP-1"])


class TestPortabilidade(BaseDados):
    def test_erros_dir_legado_e_separado(self):
        self.assertEqual(hubdados.erros_dir(), RAIZ / "scripts" / "fila" / "registros")
        os.environ["HUB_CBM_DADOS"] = str(self.dados)
        self.recarregar()
        self.assertEqual(hubdados.erros_dir(), self.dados / "erros")

    def test_responsavel_e_termos_pessoais_vem_da_config(self):
        cfg = Path(self.tmp.name) / "cfg.json"
        cfg.write_text(json.dumps({"responsavel": "Fulano Teste", "termosPessoais": ["segredo-x", ""]}), encoding="utf-8")
        os.environ["HUB_CBM_CONFIG"] = str(cfg)
        self.recarregar()
        self.assertEqual(hubdados.responsavel(), "Fulano Teste")
        self.assertIn("segredo-x", hubdados.termos_pessoais())

    def test_varredura_acha_o_que_e_so_do_dev(self):
        sys.path.insert(0, str(RAIZ / "scripts" / "manutencao"))
        import auditar_portabilidade as ap
        unidade = "C" + ":" + chr(92) + "Users" + chr(92) + "alguem"
        id_tenant = "a1" * 12
        email = "fulano" + "@" + "exemplo.com"
        texto = "\n".join([f"x = '{unidade}'", f"id = '{id_tenant}'", f"mail {email}", "nome segredo-x aqui",
                           "ok", f"exemplo '{unidade}'  # {ap.MARCA}"])
        tipos = [t for _, t, _ in ap.varrer(texto, ["segredo-x"])]
        self.assertEqual(sorted(tipos), sorted(["caminho de máquina", "id de 24 hexadecimais", "e-mail", "termo pessoal"]))
        self.assertEqual(ap.varrer("Descrição:" + chr(92) + "n texto normal"), [])  # 'o:' + barra não é unidade de disco


if __name__ == "__main__":
    unittest.main()
