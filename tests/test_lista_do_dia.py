"""Lista do dia + botões "Me inscrevi"/"Pular" (dez/2026).

Só funções puras: escolha das vagas, texto/teclado da mensagem, parsing do
botão, troca do teclado depois do clique e o que vai pra planilha. A parte
de banco usa um jobs.db temporário (monkeypatch do DB_PATH).
"""

from datetime import date

import pytest

from database import database
from exporters.sheets import valores_da_acao
from job import Job
from notifier.telegram import (
    _parsear_acao,
    _teclado_apos_acao,
    montar_lista_do_dia,
    selecionar_lista_do_dia,
)

_HOJE = date(2026, 12, 3)


def _vaga(n, relevancia=8, prazo=None, site="Gupy", lacunas=""):
    return {
        "id": f"id{n}",
        "titulo": f"Product Owner {n}",
        "empresa": f"Empresa {n}",
        "local": "São Paulo - SP",
        "link": f"https://teste.invalido/vaga/{n}",
        "site": site,
        "modalidade": "Híbrido",
        "relevancia": relevancia,
        "exploratoria": 0,
        "prazo_inscricao": prazo,
        "lacunas": lacunas,
    }


# --- selecionar_lista_do_dia ------------------------------------------------

def test_lista_respeita_tamanho_e_ordem_da_nota():
    vagas = [_vaga(i, relevancia=10 - i) for i in range(8)]
    escolhidas = selecionar_lista_do_dia(vagas, 5, 3, hoje=_HOJE)
    assert [v["id"] for v in escolhidas] == ["id0", "id1", "id2", "id3", "id4"]


def test_prazo_vencendo_passa_na_frente_da_nota():
    vagas = [_vaga(1, 10), _vaga(2, 9), _vaga(3, 6, prazo="2026-12-05")]
    escolhidas = selecionar_lista_do_dia(vagas, 2, 3, hoje=_HOJE)
    assert [v["id"] for v in escolhidas] == ["id3", "id1"]


@pytest.mark.parametrize(
    "prazo",
    ["2026-12-20", "2026-11-30", "data-invalida", None],
    ids=["prazo-longe", "prazo-vencido", "prazo-invalido", "sem-prazo"],
)
def test_prazo_nao_urgente_nao_muda_ordem(prazo):
    vagas = [_vaga(1, 10), _vaga(2, 6, prazo=prazo)]
    escolhidas = selecionar_lista_do_dia(vagas, 1, 3, hoje=_HOJE)
    assert escolhidas[0]["id"] == "id1"


# --- montar_lista_do_dia ----------------------------------------------------

def test_texto_tem_cabecalho_vagas_e_rodape():
    escolhidas = [_vaga(1, prazo="2026-12-05", lacunas="Jira/Confluence"), _vaga(2, site="ATS")]
    texto, _ = montar_lista_do_dia(escolhidas, 12, "Brasil")

    assert "Lista do dia — Brasil" in texto
    assert "2 de 12 vaga(s) nova(s)" in texto
    assert '<a href="https://teste.invalido/vaga/1">Product Owner 1</a> — Empresa 1' in texto
    assert "⏱ Gupy: formulário longo + testes" in texto
    assert "⏱ formulário curto" in texto
    assert "🗓 até 05/12" in texto
    assert "⚠️ falta Jira/Confluence" in texto
    assert "As outras 10 estão na planilha." in texto


def test_sem_sobra_nao_fala_das_outras():
    texto, _ = montar_lista_do_dia([_vaga(1)], 1, "Brasil")
    assert "As outras" not in texto


def test_teclado_tem_um_par_de_botoes_por_vaga():
    _, teclado = montar_lista_do_dia([_vaga(1), _vaga(2)], 2, "Brasil")
    linhas = teclado["inline_keyboard"]
    assert len(linhas) == 2
    assert [b["callback_data"] for b in linhas[1]] == ["ac|i|id2", "ac|p|id2"]
    assert linhas[0][0]["text"] == "✅ 1 Me inscrevi"


def test_callback_data_cabe_no_limite_do_telegram():
    # id real é md5 (32 caracteres); o Telegram aceita até 64 bytes.
    vaga = _vaga(1)
    vaga["id"] = "d41d8cd98f00b204e9800998ecf8427e"
    _, teclado = montar_lista_do_dia([vaga], 1, "Brasil")
    for botao in teclado["inline_keyboard"][0]:
        assert len(botao["callback_data"].encode()) <= 64


# --- _parsear_acao ----------------------------------------------------------

@pytest.mark.parametrize(
    "data,esperado",
    [
        ("ac|i|abc", ("abc", "inscrito")),
        ("ac|p|abc", ("abc", "pulada")),
        ("ac|ok|-", None),        # botão de confirmação, sem efeito
        ("ac|x|abc", None),
        ("fb|1|abc", None),       # botão 👍 antigo segue com o parser dele
        ("ac|i|", None),
        ("", None),
    ],
)
def test_parsear_acao(data, esperado):
    assert _parsear_acao(data) == esperado


# --- _teclado_apos_acao -----------------------------------------------------

def test_teclado_apos_acao_troca_so_a_linha_da_vaga():
    _, teclado = montar_lista_do_dia([_vaga(1), _vaga(2)], 2, "Brasil")
    novo = _teclado_apos_acao(teclado, "id2", "inscrito")
    assert novo["inline_keyboard"][0] == teclado["inline_keyboard"][0]
    assert novo["inline_keyboard"][1] == [
        {"text": "✅ 2 inscrição registrada", "callback_data": "ac|ok|-"}
    ]


def test_teclado_apos_pular():
    _, teclado = montar_lista_do_dia([_vaga(1)], 1, "Brasil")
    novo = _teclado_apos_acao(teclado, "id1", "pulada")
    assert novo["inline_keyboard"][0][0]["text"] == "⏭️ 1 pulada"


def test_teclado_apos_acao_sem_teclado_nao_quebra():
    assert _teclado_apos_acao(None, "id1", "inscrito") == {"inline_keyboard": []}


# --- valores_da_acao --------------------------------------------------------

def test_valores_da_acao():
    assert valores_da_acao("inscrito", "2026-12-03") == {
        "etapa": "inscrito",
        "data_inscricao": "2026-12-03",
        "Fiz inscrição?": True,
    }
    assert valores_da_acao("pulada", "2026-12-03") == {"Não gostei": True}
    assert valores_da_acao("outra", "2026-12-03") == {}


# --- banco ------------------------------------------------------------------

def test_banco_guarda_prazo_e_lacunas_da_lista(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "jobs.db"))
    database.iniciar_db()

    job = Job(
        titulo="Product Owner",
        empresa="Empresa Teste",
        local="São Paulo - SP",
        link="https://teste.invalido/vaga/9",
        site="Gupy",
        modalidade="Híbrido",
        publicado_em="hoje",
    )
    job.descricao = "Experiência com Jira e SQL."
    job.prazo_inscricao = "2026-12-10"
    job.relevancia = 8
    database.salvar_vaga(job, perfil_chave="brasil", digest_pendente=True)

    lista = database.obter_lista_do_dia("brasil")
    assert len(lista) == 1
    assert lista[0]["prazo_inscricao"] == "2026-12-10"
    assert "Jira/Confluence" in lista[0]["lacunas"]
    assert database.obter_link(job.id) == "https://teste.invalido/vaga/9"
    assert database.obter_lista_do_dia("internacional") == []


# --- processar_feedback_pendente (rede trocada por fake) --------------------

def test_dois_cliques_na_mesma_lista_mantem_as_duas_confirmacoes(monkeypatch):
    from notifier import telegram

    _, teclado = montar_lista_do_dia([_vaga(1), _vaga(2)], 2, "Brasil")
    mensagem = {"message_id": 77, "chat": {"id": 123}, "reply_markup": teclado}
    updates = [
        {"update_id": 1, "callback_query": {"id": "q1", "data": "ac|i|id1", "message": mensagem}},
        {"update_id": 2, "callback_query": {"id": "q2", "data": "ac|p|id2", "message": mensagem}},
    ]
    chamadas = []

    def api_falsa(metodo, payload):
        chamadas.append((metodo, payload))
        return {"ok": True, "result": updates} if metodo == "getUpdates" else {"ok": True}

    registradas = []
    monkeypatch.setattr(telegram, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(telegram, "TELEGRAM_CHAT_ID", "123")
    monkeypatch.setattr(telegram, "_chamar_api_telegram", api_falsa)
    monkeypatch.setattr(telegram, "obter_metadado", lambda chave: None)
    monkeypatch.setattr(telegram, "definir_metadado", lambda chave, valor: None)
    monkeypatch.setattr(telegram, "definir_situacao", lambda i, s: registradas.append((i, s)))

    telegram.processar_feedback_pendente(ao_registrar_acao=lambda i, a: None)

    assert registradas == [("id1", "inscrito"), ("id2", "pulada")]
    import json
    edicoes = [json.loads(p["reply_markup"]) for m, p in chamadas if m == "editMessageReplyMarkup"]
    ultima = edicoes[-1]["inline_keyboard"]
    assert ultima[0][0]["text"] == "✅ 1 inscrição registrada"
    assert ultima[1][0]["text"] == "⏭️ 2 pulada"


def test_texto_escapa_html_de_titulo_e_empresa():
    vaga = _vaga(1)
    vaga["titulo"] = "PO <Pleno> & Growth"
    vaga["empresa"] = "P&G"
    vaga["link"] = "https://teste.invalido/vaga?a=1&b=2"
    texto, _ = montar_lista_do_dia([vaga], 1, "Brasil")
    assert "PO &lt;Pleno&gt; &amp; Growth</a> — P&amp;G" in texto
    assert 'href="https://teste.invalido/vaga?a=1&amp;b=2"' in texto
