"""Testes da nota de encaixe por IA (ia/encaixe.py) que não chamam a API.

A chamada real ao Claude não roda aqui (custa dinheiro e precisa de chave).
O que tem regra de verdade é testado isolado: quando a etapa roda, como a
resposta é lida e o que acontece sem chave/currículo — a etapa nunca pode
travar o ciclo.
"""

import json

import pytest

from ia import encaixe
from ia.encaixe import deve_avaliar, interpretar_resposta, montar_mensagem_vaga
from job import Job


def _job(descricao=""):
    return Job(
        titulo="Product Owner Pleno", empresa="Empresa X", local="São Paulo - SP",
        link="https://teste.invalido/vaga/1", site="Gupy", modalidade="Híbrido",
        descricao=descricao,
    )


def test_resposta_valida_vira_resultado():
    texto = json.dumps({"nota": 8, "motivo": "Pede API e automação.", "palavras_faltantes": ["Jira", "SQL"]})
    r = interpretar_resposta(texto)
    assert (r.nota, r.motivo, r.palavras_faltantes) == (8, "Pede API e automação.", ["Jira", "SQL"])


@pytest.mark.parametrize("nota,esperada", [(14, 10), (-3, 0)])
def test_nota_travada_em_0_a_10(nota, esperada):
    texto = json.dumps({"nota": nota, "motivo": "x", "palavras_faltantes": []})
    assert interpretar_resposta(texto).nota == esperada


def test_lista_de_palavras_limitada_e_sem_vazias():
    palavras = ["", "  "] + [f"termo{i}" for i in range(20)]
    texto = json.dumps({"nota": 5, "motivo": "x", "palavras_faltantes": palavras})
    r = interpretar_resposta(texto)
    assert len(r.palavras_faltantes) == 8
    assert "" not in r.palavras_faltantes


@pytest.mark.parametrize("texto", ["", "não é json", json.dumps({"nota": 7})])
def test_resposta_fora_do_formato_vira_none(texto):
    assert interpretar_resposta(texto) is None


def test_sem_descricao_nao_avalia():
    """Sem descrição, a IA só repetiria a nota de título — não vale a chamada."""
    assert deve_avaliar(_job("")) is False
    assert deve_avaliar(_job("curta")) is False
    assert deve_avaliar(_job("x" * 300)) is True


def test_mensagem_leva_descricao_inteira():
    descricao = "Requisitos: " + "experiência com APIs REST. " * 50
    msg = montar_mensagem_vaga(_job(descricao))
    assert descricao.strip() in msg
    assert "Product Owner Pleno" in msg


def test_sem_chave_nao_chama_api(monkeypatch):
    monkeypatch.setattr(encaixe, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(encaixe, "_obter_cliente", lambda: pytest.fail("não deveria chamar a API"))
    job = _job("x" * 300)
    assert encaixe.aplicar_encaixe(job) is False
    assert job.nota_ia is None


def test_sem_curriculo_nao_chama_api(monkeypatch, tmp_path):
    monkeypatch.setattr(encaixe, "ANTHROPIC_API_KEY", "chave-de-teste")
    monkeypatch.setattr(encaixe, "CURRICULO", "")
    monkeypatch.setattr(encaixe, "CURRICULO_PATH", str(tmp_path / "nao-existe.txt"))
    monkeypatch.setattr(encaixe, "_obter_cliente", lambda: pytest.fail("não deveria chamar a API"))
    assert encaixe.avaliar_encaixe(_job("x" * 300)) is None


def test_nota_final_usa_ia_quando_existe():
    job = _job()
    job.relevancia = 6
    assert job.nota_final == 6
    job.nota_ia = 9
    assert job.nota_final == 9


class _RespostaFalsa:
    def __init__(self, texto, stop_reason="end_turn"):
        self.stop_reason = stop_reason
        self.content = [type("Bloco", (), {"type": "text", "text": texto})()]


class _ClienteFalso:
    def __init__(self, resposta):
        self.chamadas = []
        resposta_fixa = resposta
        cliente = self

        class _Messages:
            def create(self, **kwargs):
                cliente.chamadas.append(kwargs)
                return resposta_fixa

        self.beta = type("Beta", (), {"messages": _Messages()})()


def _ligar_ia(monkeypatch, resposta):
    cliente = _ClienteFalso(resposta)
    monkeypatch.setattr(encaixe, "ANTHROPIC_API_KEY", "chave-de-teste")
    monkeypatch.setattr(encaixe, "CURRICULO", "PO na Yuca; automação com Make e APIs.")
    monkeypatch.setattr(encaixe, "_obter_cliente", lambda: cliente)
    return cliente


def test_chamada_preenche_job_e_poe_curriculo_no_cache(monkeypatch):
    texto = json.dumps({"nota": 9, "motivo": "Encaixe forte.", "palavras_faltantes": ["Figma"]})
    cliente = _ligar_ia(monkeypatch, _RespostaFalsa(texto))
    job = _job("x" * 300)

    assert encaixe.aplicar_encaixe(job) is True
    assert (job.nota_ia, job.motivo_ia, job.palavras_faltantes) == (9, "Encaixe forte.", ["Figma"])

    kwargs = cliente.chamadas[0]
    bloco_curriculo = kwargs["system"][-1]
    assert "PO na Yuca" in bloco_curriculo["text"]
    assert bloco_curriculo["cache_control"] == {"type": "ephemeral"}
    assert kwargs["output_config"]["format"]["type"] == "json_schema"


def test_recusa_ou_corte_nao_vira_nota(monkeypatch):
    _ligar_ia(monkeypatch, _RespostaFalsa("{}", stop_reason="refusal"))
    job = _job("x" * 300)
    assert encaixe.aplicar_encaixe(job) is False
    assert job.nota_ia is None
