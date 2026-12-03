"""Encaixe com o currículo (Job.encaixe): o que a vaga pede que o usuário
tem e o que falta. Não pontua — só aparece na notificação e na planilha."""

from job import Job
from notifier.telegram import _linha_encaixe


def _vaga(descricao):
    vaga = Job(titulo="Product Owner", empresa="X", local="São Paulo, SP",
               link="https://x.gupy.io/1", site="Gupy", modalidade="Híbrido")
    vaga.descricao = descricao
    return vaga


def test_separa_o_que_tem_do_que_falta():
    tem, falta = _vaga(
        "Requisitos: experiência com Scrum, SQL e gestão de backlog. "
        "Desejável Jira e Python."
    ).encaixe()
    assert {"Scrum/Kanban", "SQL", "backlog e priorização"} <= set(tem)
    assert falta == ["Jira/Confluence", "Python"]


def test_anos_altos_entram_como_lacuna():
    _, falta = _vaga("Buscamos pessoa com 5+ anos de experiência em produto.").encaixe()
    assert "5+ anos de experiência" in falta


def test_sem_descricao_nao_afirma_nada():
    assert _vaga("").encaixe() == ([], [])
    assert _linha_encaixe(_vaga("")) == ""


def test_palavra_inteira_sem_falso_positivo():
    """"api" não pode bater em "rapidez", nem "sql" em "nosql"... e
    "make" (verbo em inglês) nem está na lista."""
    tem, _ = _vaga("Valorizamos rapidez. You will make an impact.").encaixe()
    assert tem == []


def test_linha_da_notificacao():
    linha = _linha_encaixe(_vaga("Scrum e Jira."))
    assert "✅ Scrum/Kanban" in linha
    assert "⚠️ falta Jira/Confluence" in linha
