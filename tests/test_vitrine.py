"""Vitrine (dez/2026): nos dias sem horário de inscrição, uma mensagem por
dia com as vagas novas, pra olhar; nos dias de inscrição, só a lista.

Funções puras (texto, teclado, horários), o banco num jobs.db temporário e
a decisão de mandar ou não com relógio, banco e Telegram falsos.
"""

from datetime import date, datetime, timezone

import pytest

import main
from database import database
from job import Job
from notifier import telegram
from notifier.telegram import _teclado_apos_acao, enviar_vitrine, montar_vitrine
from perfis import PERFIL_BR, PERFIL_INTL
from utils.sessoes import (
    FUSO_BRASILIA,
    descrever_sessao,
    proxima_sessao,
    sessoes_padrao,
    tem_sessao_no_dia,
)

_HOJE = date(2026, 12, 16)  # quarta


def _brt(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=FUSO_BRASILIA)


def _vaga(n, relevancia=8, modalidade="Híbrido", site="LinkedIn", prazo=None, **extra):
    return {
        "id": f"id{n}",
        "titulo": f"Product Owner {n}",
        "empresa": f"Empresa {n}",
        "local": "São Paulo - SP",
        "link": f"https://teste.invalido/vaga/{n}",
        "site": site,
        "modalidade": modalidade,
        "relevancia": relevancia,
        "exploratoria": 0,
        "prazo_inscricao": prazo,
        "lacunas": "",
        **extra,
    }


# --- montar_vitrine -----------------------------------------------------------

def test_cabecalho_resume_o_dia():
    vagas = [
        _vaga(1, 10, "Remoto"), _vaga(2, 9, "Híbrido", site="ATS"),
        _vaga(3, 7, "Presencial", site="Gupy"), _vaga(4, 6, "Não informado"),
    ]
    texto, _ = montar_vitrine(vagas, "Vitrine de quarta, 16/12", 2, 5, hoje=_HOJE)
    assert texto.startswith("🗞 <b>Vitrine de quarta, 16/12</b>\n━")
    assert "<b>4</b> vaga(s) nova(s) · 🔥 <b>2</b> com nota 9+" in texto
    grafico = texto[texto.index("<pre>") + 5:texto.index("</pre>")]
    assert grafico.splitlines()[:3] == [
        "Remoto     ██████████   1",
        "Híbrido    ██████████   1",
        "Presencial ██████████   1",
    ]
    assert "LinkedIn   ██████████   2" in grafico and "Gupy       █████░░░░░   1" in grafico


def test_grafico_sem_modalidade_unica_e_com_outras_fontes():
    vagas = [_vaga(1, modalidade="Remoto", site=f"Fonte{n}") for n in range(5)]
    texto, _ = montar_vitrine(vagas, "Vitrine", 2, 5, hoje=_HOJE)
    grafico = texto[texto.index("<pre>") + 5:texto.index("</pre>")]
    assert "Remoto" not in grafico
    assert grafico.splitlines()[-1].startswith("Outras")


def test_destaques_tem_cartao_e_botao_e_o_resto_vira_linha():
    vagas = [_vaga(n, 10 - n) for n in range(1, 8)]
    texto, teclado = montar_vitrine(vagas, "Vitrine", 4, 2, hoje=_HOJE)

    assert ('<blockquote>1️⃣ <b><a href="https://teste.invalido/vaga/1">Product Owner 1</a></b>\n'
            "🏢 Empresa 1\n📍 São Paulo - SP · 🔀 Híbrido\n🟢 <b>9</b>/10 · via LinkedIn</blockquote>") in texto
    assert "🟡 <b>7</b>/10" in texto and "🟠 <b>6</b>/10" in texto
    assert "👀 <b>Mais 2 vaga(s)</b> <i>(toque pra abrir)</i>\n<blockquote expandable>🟠 <b>5</b> · " in texto
    assert "Product Owner 6" in texto and "Product Owner 7" not in texto
    assert "+1 só na planilha" in texto

    botoes = [b for linha in teclado["inline_keyboard"] for b in linha]
    assert [b["text"] for b in botoes] == ["⏭️ 1", "⏭️ 2", "⏭️ 3", "⏭️ 4"]
    assert botoes[0]["callback_data"] == "ac|p|id1"
    assert [len(linha) for linha in teclado["inline_keyboard"]] == [3, 1]


def test_local_do_linkedin_fica_curto():
    vaga = _vaga(1, local="São Paulo, São Paulo, Brazil", modalidade="Remoto")
    texto, _ = montar_vitrine([vaga], "Vitrine", 6, 6, hoje=_HOJE)
    assert "📍 São Paulo · 🏠 Remoto\n" in texto


def test_prazo_vencido_fica_de_fora_e_prazo_aberto_aparece():
    vagas = [_vaga(1, prazo="2026-12-10"), _vaga(2, prazo="2026-12-20")]
    texto, teclado = montar_vitrine(vagas, "Vitrine", 6, 6, hoje=_HOJE)
    assert "Product Owner 1" not in texto
    assert "🗓 até 20/12" in texto
    assert "<b>1</b> vaga(s) nova(s)" in texto
    assert len(teclado["inline_keyboard"]) == 1


def test_proxima_lista_e_explicacao_do_botao():
    texto, _ = montar_vitrine([_vaga(1)], "Vitrine", 6, 6, hoje=_HOJE,
                              proxima="amanhã (quinta) às 20h00")
    assert "📅 Próxima lista: <b>amanhã (quinta) às 20h00</b>" in texto
    assert "⏭️ tira a vaga da próxima lista" in texto


def test_texto_da_vaga_e_escapado():
    vaga = _vaga(1, empresa="P&G <Brasil>", titulo="PO <Sênior> & cia")
    texto, _ = montar_vitrine([vaga], "Vitrine", 6, 6, hoje=_HOJE)
    assert "P&amp;G &lt;Brasil&gt;" in texto
    assert "PO &lt;Sênior&gt; &amp; cia" in texto


def test_dia_cheio_corta_pra_caber_numa_mensagem():
    link_longo = "https://br.linkedin.com/jobs/view/" + "x" * 200
    vagas = [_vaga(n, link=link_longo, titulo="Product Owner " + "y" * 60) for n in range(40)]
    texto, teclado = montar_vitrine(vagas, "Vitrine", 6, 40, hoje=_HOJE)
    assert telegram._tamanho_visivel(texto) <= telegram._LIMITE_VISIVEL
    assert "só na planilha" in texto
    assert len([b for linha in teclado["inline_keyboard"] for b in linha]) >= 1


def test_tudo_vencido_nao_manda_nada(monkeypatch):
    enviadas = []
    monkeypatch.setattr("notifier.telegram.enviar_mensagem", lambda *a, **k: enviadas.append(a) or True)
    assert enviar_vitrine([_vaga(1, prazo="2020-01-01")], "Vitrine", 6, 6) is True
    assert enviadas == []


# --- botão ⏭️ numa linha com várias vagas ---------------------------------------

def test_clique_na_vitrine_so_troca_o_botao_da_vaga():
    _, teclado = montar_vitrine([_vaga(n) for n in range(1, 5)], "Vitrine", 4, 0, hoje=_HOJE)
    novo = _teclado_apos_acao(teclado, "id2", "pulada")
    primeira = novo["inline_keyboard"][0]
    assert [b["text"] for b in primeira] == ["⏭️ 1", "✓ 2", "⏭️ 3"]
    assert primeira[1]["callback_data"] == "ac|ok|-"
    assert novo["inline_keyboard"][1] == teclado["inline_keyboard"][1]

    # Segundo clique na mesma linha mantém o primeiro.
    novo = _teclado_apos_acao(novo, "id3", "pulada")
    assert [b["text"] for b in novo["inline_keyboard"][0]] == ["⏭️ 1", "✓ 2", "✓ 3"]


# --- horários -------------------------------------------------------------------

def test_padrao_da_semana_e_proxima_sessao():
    semana = sessoes_padrao(_HOJE, {1: (20, 15), 3: (20, 0)}, dias=8)
    assert semana == [_brt(17, 20, 0), _brt(22, 20, 15)]
    assert proxima_sessao(semana, _brt(16, 19)) == _brt(17, 20, 0)
    assert proxima_sessao(semana, _brt(23, 9)) is None


def test_tem_sessao_no_dia_usa_o_dia_de_brasilia():
    # 23h15 UTC de terça é 20h15 de terça em Brasília, não quarta.
    sessao = datetime(2026, 12, 15, 23, 15, tzinfo=timezone.utc)
    assert tem_sessao_no_dia([sessao], date(2026, 12, 15))
    assert not tem_sessao_no_dia([sessao], date(2026, 12, 16))


def test_descrever_sessao():
    assert descrever_sessao(_brt(17, 20, 0), _HOJE) == "amanhã (quinta) às 20h00"
    assert descrever_sessao(_brt(22, 20, 15), _HOJE) == "terça, 22/12 às 20h15"


# --- banco ------------------------------------------------------------------------

def _salvar(n, relevancia=8, pendente=True):
    job = Job(titulo=f"Product Owner {n}", empresa=f"Empresa {n}", local="São Paulo - SP",
              link=f"https://teste.invalido/vaga/{n}", site="LinkedIn")
    job.relevancia = relevancia
    database.salvar_vaga(job, perfil_chave="brasil", digest_pendente=pendente)
    return job


def test_banco_vitrine_e_lista(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "jobs.db"))
    database.iniciar_db()
    velha, nova, pulada, fora_da_fila = _salvar(1), _salvar(2, 9), _salvar(3), _salvar(4, pendente=False)
    with database._conectar() as conn:
        conn.execute("UPDATE vagas_vistas SET encontrada_em = '2026-12-16 12:00:00'")
        conn.execute("UPDATE vagas_vistas SET encontrada_em = '2026-12-14 12:00:00' WHERE id = ?",
                     (velha.id,))
    database.definir_situacao(pulada.id, "pulada")

    vitrine = database.obter_vitrine("brasil", "2026-12-15 00:00:00")
    assert [v["id"] for v in vitrine] == [nova.id]
    assert vitrine[0]["link"] == "https://teste.invalido/vaga/2"

    # Pulada na vitrine também não volta na lista; o resto da fila continua.
    assert [v["id"] for v in database.obter_lista_do_dia("brasil")] == [nova.id, velha.id]
    assert fora_da_fila.id not in [v["id"] for v in database.obter_lista_do_dia("brasil")]


# --- quando a vitrine sai (main) ---------------------------------------------------

_PADRAO = sessoes_padrao(date(2026, 12, 14), {1: (20, 15), 3: (20, 0)}, dias=14)


@pytest.fixture
def robo(monkeypatch):
    estado = {"meta": {}, "enviadas": [], "envio_ok": True, "vagas": [_vaga(1)], "desde": []}

    def _obter_vitrine(chave, desde):
        estado["desde"].append(desde)
        return estado["vagas"]

    def _enviar(vagas, titulo, destaques, max_linhas, proxima=None, hoje=None):
        estado["enviadas"].append((titulo, proxima))
        return estado["envio_ok"]

    monkeypatch.setattr(main, "obter_metadado", estado["meta"].get)
    monkeypatch.setattr(main, "definir_metadado", estado["meta"].__setitem__)
    monkeypatch.setattr(main, "obter_vitrine", _obter_vitrine)
    monkeypatch.setattr(main, "enviar_vitrine", _enviar)
    return estado


def test_vitrine_sai_uma_vez_por_dia_depois_da_hora(robo):
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 15, 50), _PADRAO)
    assert robo["enviadas"] == []

    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 18, 40), _PADRAO)
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 21, 40), _PADRAO)
    assert robo["enviadas"] == [("Vitrine de quarta, 16/12", "amanhã (quinta) às 20h00")]
    assert robo["desde"] == ["2026-12-15 21:40:00"]  # primeira vez: últimas 24h
    assert robo["meta"]["vitrine_ultima_brasil"] == "2026-12-16 21:40:00"


def test_dia_de_inscricao_nao_tem_vitrine_e_a_marca_nao_anda(robo):
    robo["meta"]["vitrine_ultima_brasil"] = "2026-12-16 21:40:00"
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(17, 18, 40), _PADRAO)  # quinta
    assert robo["enviadas"] == []
    assert robo["meta"]["vitrine_ultima_brasil"] == "2026-12-16 21:40:00"

    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(18, 18, 40), _PADRAO)  # sexta
    assert robo["desde"] == ["2026-12-16 21:40:00"]
    assert robo["enviadas"] == [("Vitrine de sexta, 18/12", "terça, 22/12 às 20h15")]


def test_falha_no_envio_tenta_no_proximo_ciclo(robo):
    robo["envio_ok"] = False
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 18, 40), _PADRAO)
    assert "vitrine_ultima_brasil" not in robo["meta"]

    robo["envio_ok"] = True
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 21, 40), _PADRAO)
    assert len(robo["enviadas"]) == 2 and "vitrine_ultima_brasil" in robo["meta"]


def test_sem_vaga_nova_nao_manda_mas_marca_o_dia(robo):
    robo["vagas"] = []
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 18, 40), _PADRAO)
    assert robo["enviadas"] == []
    assert robo["meta"]["vitrine_ultima_brasil"] == "2026-12-16 21:40:00"


def test_dia_vem_de_brasilia_nao_de_utc(robo):
    # Vitrine às 22h40 de terça (01h40 UTC de quarta): na quarta ainda sai.
    robo["meta"]["vitrine_ultima_brasil"] = "2026-12-16 01:40:00"
    main._enviar_vitrine_do_dia(PERFIL_BR, _brt(16, 18, 40), _PADRAO)
    assert len(robo["enviadas"]) == 1


def test_lista_e_vitrine_usam_a_mesma_consulta_a_agenda(monkeypatch):
    chamadas = []
    monkeypatch.setattr(main, "MODO_LISTA_DO_DIA", True)
    monkeypatch.setattr(main, "VITRINE_DIARIA", True)
    monkeypatch.setattr(main, "sessoes_de_inscricao", lambda: chamadas.append("agenda") or [])
    monkeypatch.setattr(main, "_enviar_lista_da_sessao", lambda p, a, s: chamadas.append("lista"))
    monkeypatch.setattr(main, "_enviar_vitrine_do_dia", lambda p, a, s: chamadas.append("vitrine"))
    main._enviar_digest_diario(PERFIL_BR)
    assert chamadas == ["agenda", "lista", "vitrine"]


def test_vitrine_do_internacional_tem_o_nome_do_perfil(robo):
    main._enviar_vitrine_do_dia(PERFIL_INTL, _brt(16, 18, 40), _PADRAO)
    assert robo["enviadas"][0][0] == "🌎 Internacional · Vitrine de quarta, 16/12"
    assert "vitrine_ultima_internacional" in robo["meta"]


def test_perfil_que_ja_buscou_hoje_ainda_entrega_lista_e_vitrine(monkeypatch):
    # O internacional busca uma vez por dia (primeiro ciclo), mas a lista
    # do horário de inscrição sai no ciclo das 17h.
    chamadas = []
    monkeypatch.setattr(main, "processar_feedback_pendente", lambda **k: None)
    monkeypatch.setattr(main, "_perfil_ja_rodou_hoje", lambda p: True)
    monkeypatch.setattr(main, "ciclo_de_busca", lambda p: chamadas.append(("busca", p.chave)))
    monkeypatch.setattr(main, "_enviar_digest_diario", lambda p: chamadas.append(("entrega", p.chave)))
    main._rodar_um_ciclo_de_cada([PERFIL_INTL])
    assert chamadas == [("entrega", "internacional")]
