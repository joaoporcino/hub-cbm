"""Testes das melhorias P1, P4 e P9 do hub (alvo da classe, origem ignorada no relatório, conferência do login do MCP).

  python scripts/hooks/test_hooks_novos.py     ou     python -m unittest discover -s scripts/hooks -p "test_*.py"
"""

import io
import json
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hooks import RAIZ, Base, linhas  # noqa: E402  (também ajusta o sys.path para analise/ e mcp-metricas/)

import conferir_mcp  # noqa: E402
import guarda_skill  # noqa: E402
import registrar_sydle  # noqa: E402


class TestAlvoDaClasse(Base):
    """P1: escrita na metaclasse grava a classe alvo, achada pelo draftId."""
    META = registrar_sydle.METACLASSE
    DRAFT = "aaaaaaaaaaaaaaaaaaaaaaa1"
    ALVO = "aaaaaaaaaaaaaaaaaaaaaaa2"

    def setUp(self):
        super().setUp()
        self.notas("GDP-1")
        self.prompt("s1", "/atividade GDP-1")
        self.pegada = self.hub / "atividades/sprint-1/GDP-1/pegada.jsonl"

    def escreve(self, nome, entrada, resposta="ok"):
        ev = {"session_id": "s1", "tool_name": f"mcp__sydle-dev__{nome}", "tool_input": entrada, "tool_response": resposta}
        self.hook(registrar_sydle.main, ev)
        return linhas(self.pegada)[-1]

    def test_prepare_publicado_e_chamadas_seguintes_pelo_draft(self):
        resp = json.dumps({"ok": True, "draftId": self.DRAFT})
        a = self.escreve("sydle_draft", {"classId": self.META, "action": "prepare", "publishedObjectId": self.ALVO}, resp)
        self.assertEqual((a["alvoClassId"], a["alvoOrigem"]), (self.ALVO, "entrada"))
        for nome, extra in (("sydle_draft", {"action": "patch"}), ("sydle_content_replace_chunk", {}),
                            ("sydle_draft", {"action": "publish"})):
            l = self.escreve(nome, {"classId": self.META, "draftId": self.DRAFT, **extra})
            self.assertEqual((l["alvoClassId"], l["alvoOrigem"]), (self.ALVO, "mapa"))

    def test_resposta_em_blocos_de_texto_tambem_serve(self):
        resp = [{"type": "text", "text": json.dumps({"draftId": self.DRAFT})}]
        self.escreve("sydle_draft", {"classId": self.META, "action": "prepare", "publishedObjectId": self.ALVO}, resp)
        l = self.escreve("sydle_draft", {"classId": self.META, "draftId": self.DRAFT, "action": "patch"})
        self.assertEqual((l["alvoClassId"], l["alvoOrigem"]), (self.ALVO, "mapa"))

    def test_dois_drafts_intercalados_nao_se_misturam(self):
        outro, d2 = "aaaaaaaaaaaaaaaaaaaaaaa3", "aaaaaaaaaaaaaaaaaaaaaaa4"
        self.escreve("sydle_draft", {"classId": self.META, "action": "prepare", "publishedObjectId": self.ALVO},
                     json.dumps({"draftId": self.DRAFT}))
        self.escreve("sydle_draft", {"classId": self.META, "action": "prepare", "publishedObjectId": outro},
                     json.dumps({"draftId": d2}))
        a = self.escreve("sydle_draft", {"classId": self.META, "draftId": self.DRAFT, "action": "patch"})
        b = self.escreve("sydle_draft", {"classId": self.META, "draftId": d2, "action": "patch"})
        self.assertEqual((a["alvoClassId"], b["alvoClassId"]), (self.ALVO, outro))

    def test_classe_nova_fica_marcada(self):
        a = self.escreve("sydle_draft", {"classId": self.META, "action": "prepare"}, json.dumps({"draftId": self.DRAFT}))
        self.assertEqual((a["alvoClassId"], a["alvoOrigem"]), (registrar_sydle.ALVO_NOVA, "nova"))
        l = self.escreve("sydle_draft", {"classId": self.META, "draftId": self.DRAFT, "action": "publish"})
        self.assertEqual(l["alvoClassId"], registrar_sydle.ALVO_NOVA)

    def test_sem_mapa_usa_o_ultimo_prepare_da_sessao(self):
        self.escreve("sydle_draft", {"classId": self.META, "action": "prepare", "publishedObjectId": self.ALVO}, "ok")
        l = self.escreve("sydle_draft", {"classId": self.META, "draftId": self.DRAFT, "action": "patch"})
        self.assertEqual((l["alvoClassId"], l["alvoOrigem"]), (self.ALVO, "inferido"))

    def test_sem_pista_fica_desconhecida_e_outra_classe_nao_ganha_campo(self):
        l = self.escreve("sydle_draft", {"classId": self.META, "draftId": self.DRAFT, "action": "patch"})
        self.assertEqual((l["alvoClassId"], l["alvoOrigem"]), (registrar_sydle.ALVO_DESCONHECIDA, "desconhecido"))
        l = self.escreve("sydle_draft", {"classId": "000000000000000000000100", "action": "prepare"})
        self.assertNotIn("alvoClassId", l)


class TestRelatorioOrigemIgnorada(Base):
    """P4: vínculos de origem "ativa-global" não entram nas métricas."""

    def test_ler_registro_ignora_ativa_global(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("relatorio_metricas", RAIZ / "scripts" / "mcp-metricas" / "relatorio.py")
        rel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rel)
        self.sessoes.parent.mkdir(parents=True, exist_ok=True)
        self.sessoes.write_text("".join(json.dumps(d) + "\n" for d in [
            {"ts": "2026-11-10T10:00:00", "sessao": "a", "chave": "GDP-1", "origem": "ativa-global"},
            {"ts": "2026-11-10T10:00:00", "sessao": "b", "chave": "GDP-2", "origem": "comando"},
            {"ts": "2026-11-10T11:00:00", "sessao": "b", "chave": "GDP-3", "origem": "ativa-global"}]), encoding="utf-8")
        antigo, rel.REGISTRO = rel.REGISTRO, self.sessoes
        try:
            reg = rel.ler_registro()
        finally:
            rel.REGISTRO = antigo
        self.assertNotIn("a", reg)
        self.assertEqual(reg["b"][1], ["GDP-2"])
        self.assertEqual(len(linhas(self.sessoes)), 3)  # o arquivo não é reescrito


class TestGuardaSkillSybox(Base):
    """Ajuste: operações do SYBOX exigem só `sydle-sybox-packaging`, no lugar de field-modeling e method-development."""
    SYBOX, INSTALACAO, REPO = "000000000000000000000100", "610c210876179475a55d4537", "67a2871de137aa3afe448b7c"

    def setUp(self):
        super().setUp()
        skills = self.hub / "skills"
        for nome, hook in (("sydle-field-modeling", "  tools: [sydle_draft]\n  paths: [fields]"),
                           ("sydle-method-development", "  tools: [sydle_draft]\n  paths: [methods|scripts|publish]")):
            (skills / nome).mkdir(parents=True)
            (skills / nome / "SKILL.md").write_text(f"---\nname: {nome}\nhook:\n{hook}\n---\n", encoding="utf-8")
        (skills / "sydle-sybox-packaging").mkdir()  # como no real: sem bloco hook
        (skills / "sydle-sybox-packaging" / "SKILL.md").write_text("---\nname: sydle-sybox-packaging\n---\n", encoding="utf-8")
        for nome, valor in (("SKILLS", skills), ("ESTADO", self.hub / "skills-lidas.json"),
                            ("LOG_ERROS", self.log)):
            if hasattr(guarda_skill, nome):
                self.salvos.append((guarda_skill, nome, getattr(guarda_skill, nome)))
                setattr(guarda_skill, nome, valor)

    def checa(self, nome, entrada):
        saida, antigo = io.StringIO(), sys.stdout
        sys.stdout = saida
        try:
            guarda_skill.checar({"session_id": "s1", "tool_name": f"mcp__sydle-dev__{nome}", "tool_input": entrada})
        finally:
            sys.stdout = antigo
        return json.loads(saida.getvalue()) if saida.getvalue() else None

    def faltantes(self, nome, entrada):
        r = self.checa(nome, entrada)
        if not r:
            return []
        motivo = r["hookSpecificOutput"]["permissionDecisionReason"]
        return [s for s in ("sydle-sybox-packaging", "sydle-field-modeling", "sydle-method-development") if s in motivo]

    def carrega(self, skill):
        guarda_skill.marcar({"session_id": "s1", "tool_name": "Skill", "tool_input": {"skill": skill}})

    def test_metodos_do_sybox_exigem_a_skill_de_empacotamento(self):
        casos = [("sydle_draft", self.SYBOX, "generateWithForm"), ("sydle_draft", self.SYBOX, "publish"),
                 ("sydle_draft", self.INSTALACAO, "scheduleInstall"), ("sydle_execute_method", self.INSTALACAO, "update"),
                 ("sydle_draft", self.REPO, "createToken"), ("sydle_draft", self.REPO, "registerToken")]
        for ferr, classe, metodo in casos:
            with self.subTest(ferr=ferr, metodo=metodo):
                self.assertEqual(self.faltantes(ferr, {"classId": classe, "method": metodo, "action": "execute"}),
                                 ["sydle-sybox-packaging"])

    def test_criar_ou_editar_objeto_sybox_exige_so_a_skill_de_empacotamento(self):
        self.assertEqual(self.faltantes("sydle_draft", {"classId": self.SYBOX, "action": "patch",
                                                         "changes": [{"fieldPath": "methods[0].scripts"}]}),
                         ["sydle-sybox-packaging"])

    def test_depois_de_carregar_a_skill_passa(self):
        self.carrega("sydle-sybox-packaging")
        self.assertIsNone(self.checa("sydle_draft", {"classId": self.SYBOX, "method": "publish"}))
        self.assertIsNone(self.checa("sydle_draft", {"classId": self.SYBOX, "action": "patch"}))

    def test_nao_muda_o_que_nao_e_sybox(self):
        # classe comum com campos: continua pedindo field-modeling
        self.assertEqual(self.faltantes("sydle_draft", {"classId": "abc", "changes": [{"fieldPath": "fields[0]"}]}),
                         ["sydle-field-modeling"])
        # método de outra classe não vira regra do SYBOX, mesmo com o nome "publish"
        self.assertEqual(self.faltantes("sydle_draft", {"classId": "abc", "method": "publish"}), ["sydle-method-development"])
        # método do SYBOX fora da lista segue o mecanismo antigo (aqui: nenhum gatilho casa)
        self.assertEqual(self.faltantes("sydle_draft", {"classId": self.SYBOX, "method": "outro"}), [])
        # execute_method na classe de Instalação com outro método não exige a skill
        self.assertEqual(self.faltantes("sydle_execute_method", {"classId": self.INSTALACAO, "method": "list"}), [])
        # leitura (inspect) segue livre
        self.assertEqual(self.faltantes("sydle_draft", {"classId": self.SYBOX, "action": "inspect"}), [])


class TestRegistroPublishSybox(Base):
    """Ajuste: publish do SYBOX grava pacote, versao e artefato (só identificadores) na notas.md e na pegada."""
    SYBOX = "000000000000000000000100"

    def setUp(self):
        super().setUp()
        self.notas("GDP-1")
        self.prompt("s1", "/atividade GDP-1")
        self.dir = self.hub / "atividades/sprint-1/GDP-1"

    def escreve(self, entrada, resposta):
        self.hook(registrar_sydle.main, {"session_id": "s1", "tool_name": "mcp__sydle-dev__sydle_draft",
                                         "tool_input": entrada, "tool_response": resposta})
        return linhas(self.dir / "pegada.jsonl")[-1], (self.dir / "notas.md").read_text(encoding="utf-8")

    def resposta(self, **art):
        return {"ok": True, "output": {"artifact": {"file": "SEGREDO-ARQUIVO", "hash": "SEGREDO-HASH",
                                                      "token": "SEGREDO-TOKEN", **art}}}

    def test_publish_grava_pacote_versao_e_artefato(self):
        resp = self.resposta(package="com.cbm.x", version="1.2.3", _id="aaaaaaaaaaaaaaaaaaaaaaa1")
        for formato in (resp, json.dumps(resp), [{"type": "text", "text": json.dumps(resp)}]):
            p, notas = self.escreve({"classId": self.SYBOX, "method": "publish"}, formato)
            self.assertEqual((p["pacote"], p["versao"], p["artefato"]), ("com.cbm.x", "1.2.3", "aaaaaaaaaaaaaaaaaaaaaaa1"))
        self.assertIn("pacote=com.cbm.x, versao=1.2.3, artefato=aaaaaaaaaaaaaaaaaaaaaaa1", notas)
        self.assertNotIn("SEGREDO", notas + (self.dir / "pegada.jsonl").read_text(encoding="utf-8"))

    def test_sem_os_campos_registra_como_antes(self):
        p, notas = self.escreve({"classId": self.SYBOX, "method": "publish"}, {"ok": True, "output": {}})
        self.assertNotIn("pacote", p)
        self.assertNotIn("artefato", p)
        self.assertIn("method=publish", notas)
        self.assertNotIn("pacote=", notas)

    def test_outros_casos_nao_mudam(self):
        resp = self.resposta(package="com.cbm.x", version="1.2.3", _id="aaaaaaaaaaaaaaaaaaaaaaa1")
        p, _ = self.escreve({"classId": self.SYBOX, "method": "generateWithForm"}, resp)  # outro método
        self.assertNotIn("pacote", p)
        p, _ = self.escreve({"classId": "abc", "method": "publish"}, resp)  # outra classe
        self.assertNotIn("pacote", p)
        p, _ = self.escreve({"classId": self.SYBOX, "method": "publish"}, {"ok": False, "output": resp["output"]})
        self.assertEqual(p["resultado"], "erro")  # com erro não grava
        self.assertNotIn("pacote", p)


class TestConferirMcp(Base):
    """P9: aviso de login vencido lendo só o arquivo local."""
    AGORA = 1_800_000_000.0

    def test_avisa_so_os_ambientes_vencidos(self):
        auth = {"development": {"token": "SEGREDO-1", "expiresIn": int(self.AGORA) - 60, "validation": {"state": "VERIFIED"}},
                "homologation": {"token": "SEGREDO-2", "expiresIn": int(self.AGORA) + 7200, "validation": {"state": "VERIFIED"}},
                "production": {"token": "SEGREDO-3", "validation": {"state": "VERIFIED"}}}  # sem validade: não avisa
        av = conferir_mcp.avisos(auth, self.AGORA)
        self.assertEqual(len(av), 1)
        self.assertTrue(av[0].startswith("dev: login vencido"))

    def test_duracao_relativa_ao_savedat_e_estado_nao_verificado(self):
        auth = {"homologation": {"expiresIn": 3600, "savedAt": "2026-11-01T00:00:00Z", "validation": {"state": "FAILED"}}}
        av = conferir_mcp.avisos(auth, datetime(2026, 11, 2).timestamp())
        self.assertEqual(len(av), 2)
        self.assertIn("não verificado", av[1])

    def test_main_nao_imprime_segredo_e_nunca_falha(self):
        arq = self.hub / "auth.json"
        arq.write_text(json.dumps({"development": {"token": "SEGREDO-XYZ", "refreshToken": "SEGREDO-R", "expiresIn": 1000, "savedAt": "2026-01-01T00:00:00Z",
                                                    "user": "alguem"}}), encoding="utf-8")
        os.environ["HUB_CBM_SYDLE_AUTH"] = str(arq)
        self.addCleanup(os.environ.pop, "HUB_CBM_SYDLE_AUTH", None)
        antigo, saida = sys.stdout, io.StringIO()
        sys.stdout = saida
        try:
            conferir_mcp.main()
            arq.write_text("{ quebrado", encoding="utf-8")  # erro do próprio script: sem exceção, vai para o log
            conferir_mcp.main()
        finally:
            sys.stdout = antigo
        texto = saida.getvalue()
        self.assertIn("dev: login vencido", texto)
        for segredo in ("SEGREDO", "alguem"):
            self.assertNotIn(segredo, texto)
        self.assertIn("conferir_mcp", self.log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
