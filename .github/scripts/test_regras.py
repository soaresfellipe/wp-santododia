#!/usr/bin/env python3
"""Casos de teste vermelho/verde por check (PLANOIA-18)."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regras  # noqa: E402
import orbit_client  # noqa: E402

CFG = regras.load_config()
DROID = "factory-droid[bot]"
DROID_EMAIL = "138933559+factory-droid[bot]@users.noreply.github.com"
TRAILER = f"Co-authored-by: {DROID} <{DROID_EMAIL}>"


class TrailerTests(unittest.TestCase):
    def test_vermelho_droid_sem_trailer(self):
        commits = [{"sha": "abc", "author_name": DROID, "author_email": DROID_EMAIL, "message": "fix: algo"}]
        self.assertTrue(regras.check_trailer(commits, CFG))

    def test_vermelho_trailer_ficticio(self):
        commits = [{"sha": "abc", "author_name": DROID, "author_email": DROID_EMAIL,
                    "message": "fix: algo\n\nCo-authored-by: Droid <droid@factory.ai>"}]
        self.assertTrue(regras.check_trailer(commits, CFG))

    def test_vermelho_trailer_com_texto_extra(self):
        commits = [{"sha": "abc", "author_name": DROID, "author_email": DROID_EMAIL,
                    "message": f"fix: algo\n\n{TRAILER} invalido"}]
        self.assertTrue(regras.check_trailer(commits, CFG))

    def test_vermelho_trailer_em_paragrafo_anterior(self):
        commits = [{"sha": "abc", "author_name": DROID, "author_email": DROID_EMAIL,
                    "message": f"fix: algo\n\n{TRAILER}\n\nCorpo normal depois do trailer."}]
        self.assertTrue(regras.check_trailer(commits, CFG))

    def test_verde_droid_com_trailer_real(self):
        commits = [{"sha": "abc", "author_name": DROID, "author_email": DROID_EMAIL,
                    "message": f"fix: algo\n\n{TRAILER}"}]
        self.assertEqual(regras.check_trailer(commits, CFG), [])

    def test_verde_trailer_com_outros_trailers(self):
        commits = [{"sha": "abc", "author_name": DROID, "author_email": DROID_EMAIL,
                    "message": f"fix: algo\n\nSigned-off-by: Ana <ana@amicatek.com>\n{TRAILER}"}]
        self.assertEqual(regras.check_trailer(commits, CFG), [])

    def test_verde_humano_sem_trailer(self):
        commits = [{"sha": "abc", "author_name": "Heitor", "author_email": "heitor@amicatek.com",
                    "message": "fix: algo"}]
        self.assertEqual(regras.check_trailer(commits, CFG), [])


class AceiteTests(unittest.TestCase):
    CARD = "Card: https://orbit.amicatek.app/tasks/01a2c7e0-f6d3-75d4-bb35-1824dd7654b1\n"

    def test_vermelho_sem_card(self):
        self.assertTrue(regras.check_aceite("Critério de aceite: algo", CFG))

    def test_vermelho_card_sem_aceite(self):
        self.assertTrue(regras.check_aceite(self.CARD, CFG))

    def test_vermelho_aceite_vazio_em_negrito(self):
        self.assertTrue(regras.check_aceite(self.CARD + "**Critério de aceite:**\n\n**Critério de aceite:**   \n", CFG))

    def test_verde_card_com_aceite(self):
        body = self.CARD + "Critério de aceite: o check falha quando falta o item.\n"
        self.assertEqual(regras.check_aceite(body, CFG), [])

    def test_verde_aceite_em_negrito(self):
        body = self.CARD + "**Critério de aceite:** texto preenchido\n"
        self.assertEqual(regras.check_aceite(body, CFG), [])

    def test_verde_aceite_multilinha(self):
        body = self.CARD + "Critério de aceite:\n- o check falha quando falta o item.\n"
        self.assertEqual(regras.check_aceite(body, CFG), [])

    def test_verde_aceite_multilinha_com_linha_em_branco(self):
        body = self.CARD + "Critério de aceite:\n\n- o check falha quando falta o item.\n"
        self.assertEqual(regras.check_aceite(body, CFG), [])

    def test_extract_card_id_da_url(self):
        self.assertEqual(regras.extract_card_id(self.CARD, CFG), "01a2c7e0-f6d3-75d4-bb35-1824dd7654b1")
        self.assertIsNone(regras.extract_card_id("Card: PLANOIA-18", CFG))

    def test_verde_card_no_orbit_com_aceite(self):
        self.assertEqual(regras.check_aceite(self.CARD, CFG, card_text="o check falha quando falta o item"), [])

    def test_vermelho_card_no_orbit_sem_aceite(self):
        self.assertTrue(regras.check_aceite(self.CARD, CFG, card_text=""))

    def test_vermelho_card_no_orbit_ignora_espelho_do_pr(self):
        body = self.CARD + "Critério de aceite: espelho no PR\n"
        self.assertTrue(regras.check_aceite(body, CFG, card_text=""))

    def test_orbit_obrigatorio_sem_token_falha_fechado_mesmo_com_espelho(self):
        cfg = dict(CFG, orbit_required=True)
        body = self.CARD + "Critério de aceite: espelho no PR\n"
        errs = regras.evaluate_aceite(body, cfg, "", lambda c, t, i: "x")
        self.assertTrue(any("ORBIT_READ_TOKEN ausente" in e for e in errs))

    def test_orbit_obrigatorio_criterio_so_no_pr_e_ausente_no_orbit_falha(self):
        cfg = dict(CFG, orbit_required=True)
        body = self.CARD + "Critério de aceite: só no PR\n"
        errs = regras.evaluate_aceite(body, cfg, "tok", lambda c, t, i: "")
        self.assertTrue(any("card do Orbit" in e for e in errs))

    def test_orbit_obrigatorio_criterio_no_orbit_sucesso(self):
        cfg = dict(CFG, orbit_required=True)
        body = self.CARD + "sem espelho\n"
        errs = regras.evaluate_aceite(body, cfg, "tok", lambda c, t, i: "critério vindo do card")
        self.assertEqual(errs, [])

    def test_orbit_obrigatorio_erro_de_leitura_falha_fechado(self):
        cfg = dict(CFG, orbit_required=True)
        def boom(c, t, i):
            raise RuntimeError("HTTP 500")
        errs = regras.evaluate_aceite(self.CARD, cfg, "tok", boom)
        self.assertTrue(any("falha ao ler o card no Orbit" in e for e in errs))

    def test_repo_sem_integracao_usa_espelho(self):
        cfg = dict(CFG, orbit_required=False)
        body = self.CARD + "Critério de aceite: espelho no PR\n"
        self.assertEqual(regras.evaluate_aceite(body, cfg, "", lambda c, t, i: ""), [])

    def test_vermelho_acceptance_text_secao_vazia_nao_herda_titulo(self):
        task = {"description": "## Critério de aceite\n## Contexto\ntexto"}
        self.assertEqual(orbit_client.acceptance_text(task), "")

    def test_vermelho_acceptance_text_secao_vazia_nao_herda_campo(self):
        task = {"description": "## Critério de aceite\nContexto: nenhum"}
        self.assertEqual(orbit_client.acceptance_text(task), "")

    def test_verde_acceptance_text_linha_em_branco_antes_do_bullet(self):
        task = {"description": "## Critério de aceite\n\n- o check falha quando falta o item.\n\nOutra seção"}
        self.assertEqual(orbit_client.acceptance_text(task), "o check falha quando falta o item.")

    def test_vermelho_espelho_nao_herda_titulo(self):
        body = self.CARD + "Critério de aceite:\n\n## Contexto\ntexto\n"
        self.assertTrue(regras.check_aceite(body, CFG))

    def test_escopo_exige_tasks_read(self):
        me = {"workspaces": [{"id": "ws", "scopes": ["tasks:write"], "project_ids": ["proj"]}]}
        calls = [(200, me), (200, {"items": [{"id": "proj"}]}), (200, {"description": "ok"})]
        with mock.patch.object(orbit_client, "_request", side_effect=calls):
            with self.assertRaises(orbit_client.OrbitError):
                orbit_client.read_card("https://orbit.example", "tok", "ws", "proj", "task")

    def test_vermelho_acceptance_text_so_marcador(self):
        self.assertEqual(orbit_client.acceptance_text({"description": "## Critério de aceite: -"}), "")
        self.assertEqual(orbit_client.acceptance_text({"description": "## Critério de aceite\n- "}), "")
        self.assertEqual(orbit_client.acceptance_text({"description": "## Critério de aceite\n1."}), "")

    def test_vermelho_aceite_so_marcador_no_pr(self):
        self.assertTrue(regras.check_aceite(self.CARD + "Critério de aceite: -\n", CFG))

    def test_vermelho_card_text_so_marcador(self):
        self.assertTrue(regras.check_aceite(self.CARD, CFG, card_text="-"))

    def test_acceptance_text_do_card(self):
        task = {"description": "## Critério de aceite\n- o check falha quando falta o item.\n\nOutra seção"}
        self.assertEqual(orbit_client.acceptance_text(task), "o check falha quando falta o item.")
        self.assertEqual(orbit_client.acceptance_text({"description": "sem criterio"}), "")


class FechamentoTests(unittest.TestCase):
    BASE = "Fecha PLANOIA-18\n"

    def test_vermelho_sem_custo(self):
        body = self.BASE + "Saiu: x\nQuebrou: nada\nTempo: 1 min\nFonte: teste\n"
        self.assertTrue(regras.check_fechamento(body, CFG))

    def test_vermelho_campos_em_blocos_diferentes(self):
        body = self.BASE + "Saiu: x\nQuebrou: nada\nTempo: 1 min\nFonte: teste\n"
        extra = "Custo: não medido\n"
        self.assertTrue(regras.check_fechamento(body, CFG, extra))

    def test_vermelho_custo_vazio_nao_consome_proxima_linha(self):
        body = self.BASE + "Saiu: x\nQuebrou: nada\nTempo: 1 min\nCusto:\nFonte: teste\n"
        self.assertTrue(regras.check_fechamento(body, CFG))

    def test_vermelho_campo_em_negrito_vazio(self):
        body = self.BASE + "Saiu: x\nQuebrou: nada\nTempo: 1 min\n**Custo:**   \nFonte: teste\n"
        self.assertTrue(regras.check_fechamento(body, CFG))

    def test_verde_cinco_campos(self):
        body = self.BASE + ("Saiu: x\nQuebrou: nada\nTempo: 1 min\n"
                            "Custo: não medido\nFonte: teste\n")
        self.assertEqual(regras.check_fechamento(body, CFG), [])

    def test_verde_campos_em_comentario(self):
        extra = ("Fechamento:\nSaiu: x\nQuebrou: nada\nTempo: 1 min\n"
                 "Custo: não medido\nFonte: teste\n")
        self.assertEqual(regras.check_fechamento("Fecha PLANOIA-18\n", CFG, extra), [])

    def test_verde_campo_longo_com_espacos_linear(self):
        body = self.BASE + "Saiu: a" + " " * 30000 + "x\nQuebrou: nada\nTempo: 1 min\nCusto: não medido\nFonte: teste\n"
        t0 = time.monotonic()
        self.assertEqual(regras.check_fechamento(body, CFG), [])
        self.assertLess(time.monotonic() - t0, 1.0)

    def test_vermelho_fechamento_por_commit_sem_registro(self):
        self.assertTrue(regras.check_fechamento("Resumo qualquer\n", CFG, "", "Closes #10"))

    def test_verde_fechamento_por_commit_com_registro(self):
        body = "Resumo qualquer\n" + ("Saiu: x\nQuebrou: nada\nTempo: 1 min\n"
                                      "Custo: não medido\nFonte: teste\n")
        self.assertEqual(regras.check_fechamento(body, CFG, "", "Closes #10"), [])

    def test_verde_commit_sem_fechamento(self):
        self.assertEqual(regras.check_fechamento("Resumo qualquer\n", CFG, "", "fix: ajuste"), [])

    def test_verde_sem_fechamento(self):
        self.assertEqual(regras.check_fechamento("Card: PLANOIA-18\n", CFG), [])

    def test_verde_keyword_sem_alvo_nao_ativa_fechamento(self):
        self.assertEqual(regras.check_fechamento("Fixes the regression\n\nSaiu: x\n", CFG), [])

    def test_verde_fecha_com_referencia(self):
        body = "Fecha #12\n" + ("Saiu: x\nQuebrou: nada\nTempo: 1 min\n"
                                "Custo: não medido\nFonte: teste\n")
        self.assertEqual(regras.check_fechamento(body, CFG), [])


if __name__ == "__main__":
    rule = sys.argv[1] if len(sys.argv) > 1 else None
    if rule:
        mapping = {"trailer": TrailerTests, "aceite": AceiteTests, "fechamento": FechamentoTests}
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(mapping[rule])
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        sys.exit(0 if result.wasSuccessful() else 1)
    unittest.main()
