"""Lista nos horários de inscrição da agenda (dez/2026): quando a lista sai,
o plano B sem agenda e a leitura da resposta do Apps Script."""

from datetime import date, datetime, timedelta, timezone

import pytest

from exporters.sheets import parsear_sessoes
from utils.sessoes import FUSO_BRASILIA, sessao_da_vez, sessoes_padrao

_PADRAO = {1: (20, 15), 3: (20, 0)}
_TRES_HORAS = timedelta(hours=3)


def _brt(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=FUSO_BRASILIA)


# --- sessoes_padrao -----------------------------------------------------------

def test_padrao_terca_e_quinta():
    assert sessoes_padrao(date(2026, 12, 15), _PADRAO) == [_brt(15, 20, 15)]  # terça
    assert sessoes_padrao(date(2026, 12, 17), _PADRAO) == [_brt(17, 20, 0)]   # quinta


def test_padrao_sem_sessao_nos_outros_dias():
    assert sessoes_padrao(date(2026, 12, 16), _PADRAO) == []  # quarta


# --- sessao_da_vez ------------------------------------------------------------

@pytest.mark.parametrize("agora, esperado", [
    (_brt(15, 15, 30), None),               # ciclo das 14h: ainda cedo
    (_brt(15, 17, 15), _brt(15, 20, 15)),   # 3h antes: já sai
    (_brt(15, 18, 40), _brt(15, 20, 15)),   # fim do ciclo das 17h
    (_brt(15, 21, 40), _brt(15, 20, 15)),   # ciclo das 17h falhou: sai atrasada
    (_brt(16, 18, 40), None),               # dia seguinte: não repete a de ontem
])
def test_sessao_da_vez(agora, esperado):
    assert sessao_da_vez([_brt(15, 20, 15)], agora, _TRES_HORAS) == esperado


def test_duas_sessoes_no_dia_vale_a_mais_recente():
    sessoes = [_brt(19, 14, 0), _brt(19, 20, 0)]
    assert sessao_da_vez(sessoes, _brt(19, 12, 0), _TRES_HORAS) == _brt(19, 14, 0)
    assert sessao_da_vez(sessoes, _brt(19, 18, 0), _TRES_HORAS) == _brt(19, 20, 0)


def test_dia_e_o_de_brasilia_nao_o_utc():
    """Sessão às 22h de Brasília é 01h UTC do dia seguinte — continua sendo
    a sessão de hoje pra quem está em Brasília."""
    sessao = _brt(15, 22, 0).astimezone(timezone.utc)
    agora = _brt(15, 20, 0).astimezone(timezone.utc)
    assert sessao_da_vez([sessao], agora, _TRES_HORAS) == sessao


def test_sem_sessao():
    assert sessao_da_vez([], _brt(15, 19, 0), _TRES_HORAS) is None


# --- parsear_sessoes ----------------------------------------------------------

def test_parsear_sessoes_do_apps_script():
    corpo = {"ok": True, "sessoes": [
        {"inicio": "2026-12-15T23:15:00.000Z", "fim": "2026-12-16T00:15:00.000Z"},
        {"inicio": "sem data"},
        {"fim": "2026-12-17T00:00:00.000Z"},
    ]}
    sessoes = parsear_sessoes(corpo)
    assert sessoes == [_brt(15, 20, 15)]


def test_parsear_sessoes_lista_vazia_e_resposta_estranha():
    assert parsear_sessoes({"ok": True, "sessoes": []}) == []
    assert parsear_sessoes({"ok": True}) is None


# --- _enviar_lista_da_sessao (main.py) ---------------------------------------

import main  # noqa: E402
from perfis import PERFIL_BR  # noqa: E402


@pytest.fixture
def robo(monkeypatch):
    """main com relógio, agenda, banco e Telegram falsos."""
    estado = {"agora": _brt(15, 18, 40), "agenda": [_brt(15, 20, 15)], "envio_ok": True,
              "meta": {}, "enviadas": [], "arquivou": 0}

    class _Relogio(datetime):
        @classmethod
        def now(cls, tz=None):
            return estado["agora"].astimezone(tz) if tz else estado["agora"]

    def _enviar(vagas, titulo, *args, **kwargs):
        estado["enviadas"].append(titulo)
        return estado["envio_ok"]

    def _arquivar():
        estado["arquivou"] += 1
        return True

    monkeypatch.setattr(main, "datetime", _Relogio)
    monkeypatch.setattr(main, "sessoes_de_inscricao", lambda: estado["agenda"])
    monkeypatch.setattr(main, "obter_metadado", estado["meta"].get)
    monkeypatch.setattr(main, "definir_metadado", estado["meta"].__setitem__)
    monkeypatch.setattr(main, "obter_lista_do_dia", lambda chave: [{"id": "x"}])
    monkeypatch.setattr(main, "enviar_lista_do_dia", _enviar)
    monkeypatch.setattr(main, "marcar_digest_enviado", lambda chave: None)
    monkeypatch.setattr(main, "arquivar_antigas", _arquivar)
    return estado


def test_lista_sai_uma_vez_por_sessao(robo):
    main._enviar_lista_da_sessao(PERFIL_BR)
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert robo["enviadas"] == ["Inscrições de hoje — 20h15"]
    assert robo["arquivou"] == 1


def test_sem_horario_na_agenda_nao_manda(robo):
    robo["agenda"] = []
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert robo["enviadas"] == []


def test_agenda_fora_do_ar_usa_horario_padrao(robo):
    robo["agenda"] = None
    robo["agora"] = _brt(17, 18, 30)  # quinta
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert robo["enviadas"] == ["Inscrições de hoje — 20h00"]

    robo["agora"] = _brt(16, 18, 30)  # quarta: sem sessão padrão
    robo["enviadas"].clear()
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert robo["enviadas"] == []


def test_falha_no_envio_tenta_de_novo(robo):
    robo["envio_ok"] = False
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert robo["meta"] == {} and robo["arquivou"] == 0

    robo["envio_ok"] = True
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert len(robo["enviadas"]) == 2 and robo["arquivou"] == 1


def test_agenda_e_padrao_no_mesmo_horario_nao_repetem_a_lista(robo):
    robo["agenda"] = [_brt(15, 20, 15).astimezone(timezone.utc)]
    main._enviar_lista_da_sessao(PERFIL_BR)
    robo["agenda"] = None  # próximo ciclo: Apps Script fora do ar
    robo["agora"] = _brt(15, 21, 40)
    main._enviar_lista_da_sessao(PERFIL_BR)
    assert len(robo["enviadas"]) == 1
