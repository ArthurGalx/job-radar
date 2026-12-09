"""Fonte "e-mail" (scrapers/email_alertas.py): leitura dos alertas do
LinkedIn e do Glassdoor que o Apps Script devolve.

As fixtures têm o formato dos e-mails reais de dez/2026, com nome, e-mail
e tokens trocados por marcadores — o repositório é público.
"""

from pathlib import Path

import pytest

from scrapers import email_alertas
from scrapers.email_alertas import vagas_do_glassdoor, vagas_do_linkedin, vagas_dos_emails

_FIXTURES = Path(__file__).parent / "fixtures"
_LINKEDIN = (_FIXTURES / "alerta_linkedin.txt").read_text(encoding="utf-8")
_GLASSDOOR = (_FIXTURES / "alerta_glassdoor.html").read_text(encoding="utf-8")


# --- LinkedIn ---------------------------------------------------------------

def test_linkedin_le_todas_as_vagas_inclusive_de_outros_alertas():
    vagas = vagas_do_linkedin(_LINKEDIN)
    assert [(v.titulo, v.empresa, v.local) for v in vagas] == [
        ("Product Owner – AI Deployment", "Volix", "São Paulo, SP"),
        ("Product Owner - Programa de Pontos", "BTG Pactual", "São Paulo, SP"),
        ("Product Manager", "Clicksign", "Brasil"),
        ("PO - Product Owner - REMOTO", "Verity", "Remoto"),
        ("Especialista em Soluções de Negócio (AI-First)", "Caiena | Tecnologia e Design", "Brasil"),
    ]


def test_linkedin_link_limpo_sem_token():
    vagas = vagas_do_linkedin(_LINKEDIN)
    assert vagas[0].link == "https://www.linkedin.com/jobs/view/4497475396"
    assert all("?" not in v.link and "SEGREDO" not in v.link for v in vagas)
    assert {v.site for v in vagas} == {"LinkedIn"}


def test_linkedin_link_serve_pra_buscar_descricao():
    from scrapers.descricao_linkedin import extrair_id
    assert extrair_id(vagas_do_linkedin(_LINKEDIN)[1].link) == "4473586338"


def test_linkedin_modalidade_so_quando_o_card_diz():
    vagas = {v.empresa: v for v in vagas_do_linkedin(_LINKEDIN)}
    assert vagas["Verity"].modalidade == "Remoto"
    assert vagas["Volix"].modalidade == ""


@pytest.mark.parametrize("texto", ["", "Olá.\nNenhuma vaga hoje.", None])
def test_linkedin_sem_vaga(texto):
    assert vagas_do_linkedin(texto) == []


# --- Glassdoor --------------------------------------------------------------

def test_glassdoor_le_empresa_titulo_local_e_idade():
    vagas = vagas_do_glassdoor(_GLASSDOOR)
    assert [(v.empresa, v.titulo, v.local, v.publicado_em) for v in vagas] == [
        ("Banco Daycoval", "Analista de Negócios Sênior - (IA)", "São Paulo, São Paulo", "há 6 dias"),
        ("Futebol Interativo", "Product Owner (PO)", "Remoto", "hoje"),
    ]


def test_glassdoor_link_limpo_e_ignora_links_que_nao_sao_vaga():
    vagas = vagas_do_glassdoor(_GLASSDOOR)
    assert [v.link for v in vagas] == [
        "https://www.glassdoor.com.br/job-listing/j?jl=1010342921089",
        "https://www.glassdoor.com.br/job-listing/j?jl=1010338294409",
    ]
    assert vagas[0].id != vagas[1].id  # ver Job.id: o jl é o identificador
    assert {v.site for v in vagas} == {"Glassdoor"}
    assert vagas[1].modalidade == "Remoto"


# --- junção -----------------------------------------------------------------

def test_vagas_dos_emails_escolhe_leitor_pelo_remetente_e_tira_repetida():
    emails = [
        {"remetente": "jobalerts-noreply@linkedin.com", "corpo": _LINKEDIN},
        {"remetente": "JobAlerts-NoReply@linkedin.com", "corpo": _LINKEDIN},  # mesmo alerta de novo
        {"remetente": "noreply@glassdoor.com", "corpo": _GLASSDOOR},
        {"remetente": "outro@exemplo.invalido", "corpo": _LINKEDIN},
    ]
    vagas = vagas_dos_emails(emails)
    assert len(vagas) == 5 + 2
    assert len({v.link for v in vagas}) == len(vagas)


def test_vagas_dos_emails_vazio():
    assert vagas_dos_emails([]) == []
    assert vagas_dos_emails(None) == []


# --- chamada ao Apps Script (rede trocada por fake) -------------------------

class _RespostaFalsa:
    def __init__(self, corpo):
        self._corpo = corpo

    def raise_for_status(self):
        pass

    def json(self):
        return self._corpo


def test_scraper_manda_token_e_acao_e_le_resposta(monkeypatch):
    enviados = {}

    def post_falso(url, json, timeout):
        enviados.update(json)
        return _RespostaFalsa({"ok": True, "emails": [
            {"remetente": "noreply@glassdoor.com", "corpo": _GLASSDOOR},
        ]})

    monkeypatch.setattr(email_alertas, "SHEETS_WEBHOOK_URL", "https://exemplo.invalido/exec")
    monkeypatch.setattr(email_alertas, "SHEETS_TOKEN", "tok")
    monkeypatch.setattr(email_alertas.requests, "post", post_falso)

    vagas = email_alertas.EmailAlertasScraper(termos_busca=[]).buscar_vagas()
    assert enviados == {"token": "tok", "acao": "emails"}
    assert len(vagas) == 2


def test_scraper_script_antigo_ou_sem_config_devolve_vazio(monkeypatch):
    monkeypatch.setattr(email_alertas, "SHEETS_WEBHOOK_URL", "")
    assert email_alertas.EmailAlertasScraper(termos_busca=[]).buscar_vagas() == []

    monkeypatch.setattr(email_alertas, "SHEETS_WEBHOOK_URL", "https://exemplo.invalido/exec")
    monkeypatch.setattr(email_alertas, "SHEETS_TOKEN", "tok")
    monkeypatch.setattr(
        email_alertas.requests, "post",
        lambda url, json, timeout: _RespostaFalsa({"ok": False, "erro": "TypeError: colunas is undefined"}),
    )
    assert email_alertas.EmailAlertasScraper(termos_busca=[]).buscar_vagas() == []
