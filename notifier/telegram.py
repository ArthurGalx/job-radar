
import html
import json
from collections import Counter
from datetime import date
from urllib.parse import quote

import requests

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
from database.database import definir_feedback, definir_metadado, definir_situacao, obter_metadado
from logger import get_logger

logger = get_logger()


def enviar_mensagem(texto: str, reply_markup: dict | None = None) -> bool:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram não configurado (token/chat_id ausentes no .env). Pulando envio.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    # Telegram exige reply_markup como string JSON quando o corpo do POST é
    # form-encoded (o `data=` abaixo) — passar o dict cru falha silenciosamente
    # (o teclado não aparece, sem erro nenhum reportado pela API).
    if reply_markup is not None:
        payload["reply_markup"] = json.dumps(reply_markup)

    try:
        resposta = requests.post(url, data=payload, timeout=10)
        resposta.raise_for_status()
        return True
    # MEDIDO: logar a exceção direta (`{e}`) põe a URL inteira no log —
    # `url` tem o token embutido (bot{TOKEN}/sendMessage), e a mensagem
    # padrão de erro de conexão do requests/urllib3 (ProxyError,
    # ConnectionError...) inclui a URL completa que falhou. 6 ocorrências
    # reais em jobradar.log confirmaram o vazamento: arquivo é gitignored
    # (não vai pro repo) mas existe em disco e o GitHub Actions manda a
    # mesma mensagem pro stdout do job, visível em log de execução. HTTPError
    # (erro de resposta, ex: 401/403 do próprio Telegram) tem `.response`
    # com status e motivo, sem token nenhum — loga isso. Qualquer outra
    # RequestException (falha de conexão, nunca chegou a ter resposta) loga
    # só o tipo da exceção — nunca `str(e)`, nunca `url`.
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        motivo = e.response.reason if e.response is not None else "sem detalhe"
        logger.error(f"Erro ao enviar mensagem no Telegram: HTTP {status} ({motivo})")
        return False
    except requests.RequestException as e:
        logger.error(
            f"Erro ao enviar mensagem no Telegram: {type(e).__name__} "
            "(falha de conexão, sem resposta do servidor)"
        )
        return False


def _linha_relevancia(pontos: int) -> str:
    """Renderiza Job.relevancia (0-10, ver pontuar_relevancia em job.py) como
    estrelas — 10 pontos vira 5 estrelas, arredondado (6/10 vira 3, não 2.5).
    Não é filtro, só destaque visual pra priorizar leitura entre as vagas
    aprovadas do ciclo (item 07 da auditoria: com ~320 vaga/dia, tudo
    chegava com o mesmo destaque)."""
    # (pontos + 1) // 2 em vez de round(pontos / 2): round() do Python
    # arredonda .5 pro par mais próximo (5/10 vira 2 estrelas, 7/10 vira 4)
    # — inconsistente e contraintuitivo pra quem só olha o emoji. Assim
    # sempre arredonda .5 pra cima (5/10 = 3, 7/10 = 4, sempre igual).
    cheias = (pontos + 1) // 2
    return "⭐" * cheias + "☆" * (5 - cheias) + f" ({pontos}/10)"


def _teclado_feedback(job_id: str) -> dict:
    """Teclado inline 👍/👎 anexado à notificação — callback_data carrega a
    direção (1/0) e o id do Job (hash md5, 32 chars), separados por "|".
    Formato curto de propósito: o limite real do Telegram pra callback_data
    é 64 bytes, e "fb|1|" + hash já usa 37 — sobra margem, mas não dá pra
    ser generoso (ex: guardar o link inteiro não caberia).

    Sem ISSO gravado no botão, o callback_query que chega quando alguém
    aperta não tem como saber DE QUAL vaga — a mensagem em si não é
    suficiente (ver processar_feedback_pendente)."""
    return {
        "inline_keyboard": [[
            {"text": "👍", "callback_data": f"fb|1|{job_id}"},
            {"text": "👎", "callback_data": f"fb|0|{job_id}"},
        ]]
    }


def _linha_aviso_antiga(job) -> str:
    """Aviso quando Job.publicacao_antiga é True (publicado_em bate "há X
    meses/anos") — a vaga ainda passou no filtro e está sendo notificada
    (ver main.py: só muda pra digest em vez de imediata, nunca é
    descartada — "duplicar/mostrar é aceitável, perder não" é o mesmo
    princípio do digest), mas sem essa linha a mensagem parece uma vaga
    fresca igual a qualquer outra, quando na real pode já estar
    preenchida há tempos."""
    if not job.publicacao_antiga:
        return ""
    return f"⚠️ <b>Postada {job.publicado_em}</b> — pode já estar preenchida.\n"


def _linha_prazo(job) -> str:
    """Data-limite de inscrição, quando a fonte informa (ver
    Job.prazo_inscricao). Vaga comum fica aberta até preencher; programa
    de trainee fecha em data marcada, e perder o prazo custa o ano — por
    isso o prazo vem antes do link, e encerrado vem com aviso em vez de
    ser escondido (a data pode ter sido extraída errado do texto)."""
    if not job.prazo_inscricao:
        return ""
    dia, mes, ano = job.prazo_inscricao[8:10], job.prazo_inscricao[5:7], job.prazo_inscricao[:4]
    if job.prazo_encerrado:
        return f"<b>⚠️ Inscrições encerradas em:</b> {dia}/{mes}/{ano}\n"
    return f"<b>🗓 Inscrições até:</b> {dia}/{mes}/{ano}\n"


_MAX_ITENS_ENCAIXE = 5


def _linha_encaixe(job) -> str:
    """O que a vaga pede que você tem e o que falta (ver Job.encaixe). Só
    aparece com descrição — sem ela não dá pra afirmar nada."""
    tem, falta = job.encaixe()
    if not (tem or falta):
        return ""
    partes = []
    if tem:
        partes.append("✅ " + ", ".join(tem[:_MAX_ITENS_ENCAIXE]))
    if falta:
        partes.append("⚠️ falta " + ", ".join(falta))
    return f"<b>Encaixe:</b> {' · '.join(partes)}\n"


def notificar_vaga(job) -> bool:
    # Linha de publicação só aparece quando a fonte expõe isso (nem toda
    # expõe — ver Job.publicado_em / extrair_data_publicacao em job.py).
    linha_publicacao = f"<b>Publicada:</b> {job.publicado_em}\n" if job.publicado_em else ""
    linha_modalidade = f"<b>Modalidade:</b> {job.modalidade}\n" if job.modalidade else ""
    texto = (
        f"🚨 <b>Nova vaga encontrada!</b>\n\n"
        f"{_linha_aviso_antiga(job)}"
        f"<b>Relevância:</b> {_linha_relevancia(job.relevancia)}\n"
        f"<b>Motivo:</b> {job.motivo}\n"
        f"{_linha_encaixe(job)}"
        f"<b>Empresa:</b> {job.empresa}\n"
        f"<b>Cargo:</b> {job.titulo}\n"
        f"<b>Nível:</b> {job.senioridade}\n"
        f"<b>Local:</b> {job.local}\n"
        f"{linha_modalidade}"
        f"<b>Site:</b> {job.site}\n"
        f"{linha_publicacao}\n"
        f"Encontrada agora\n\n"
        f"<b>Link:</b>\n{job.link}"
    )
    return enviar_mensagem(texto, reply_markup=_teclado_feedback(job.id))


def notificar_vaga_exploratoria(job) -> bool:
    """Vaga achada via eixo Ibérico (Portugal/Espanha) — fisicamente lá, não
    remota. Mensagem separada de notificar_vaga() de propósito: mandar isso
    pelo template normal sugeriria "achado remoto de verdade", quando na
    real é presencial/híbrida encontrada por busca geográfica dedicada (ver
    CIDADES_EUROPA_IBERICA em config.py/config_intl.py). Compartilhada pelos
    dois pipelines que têm esse eixo (main.py e main_intl.py) — texto já era
    genérico o bastante pros dois antes de virar função só de um deles,
    então movida pra cá em vez de duplicada.
    """
    linha_modalidade = f"<b>Modalidade:</b> {job.modalidade}\n" if job.modalidade else ""
    texto = (
        f"🧭 <b>Vaga exploratória (Portugal/Espanha)</b>\n\n"
        f"{_linha_aviso_antiga(job)}"
        f"<b>Relevância:</b> {_linha_relevancia(job.relevancia)}\n"
        f"<b>Motivo:</b> {job.motivo}\n"
        f"<b>Empresa:</b> {job.empresa}\n"
        f"<b>Cargo:</b> {job.titulo}\n"
        f"<b>Nível:</b> {job.senioridade}\n"
        f"<b>Local:</b> {job.local}\n"
        f"{linha_modalidade}"
        f"<b>Site:</b> {job.site}\n\n"
        f"Achada via busca por Portugal/Espanha — modalidade não confirmada "
        f"como remota, pode ser presencial ou híbrida. Confirma no link.\n\n"
        f"<b>Link:</b>\n{job.link}"
    )
    return enviar_mensagem(texto, reply_markup=_teclado_feedback(job.id))


# Margem sob o limite real do Telegram (4096 caracteres por mensagem) —
# sobra pra cabeçalho/rodapé e pra emoji/acentuação que ocupam mais de 1
# "caractere" em contagem de bytes.
_LIMITE_CHARS_DIGEST = 3500


def montar_digest(vagas: list[tuple], rotulo_perfil: str) -> list[str]:
    """Monta o texto do digest diário (item 08) a partir do que
    obter_vagas_pendentes_digest() devolve — já vem ordenado da mais
    relevante pra menos. Devolve uma LISTA de mensagens, não uma só: com
    ~93% do volume indo pro digest (ver LIMIAR_DIGEST_IMEDIATO em
    config.py), um dia cheio passa fácil dos 4096 caracteres do Telegram
    — quebra em partes numeradas em vez de estourar/truncar."""
    linhas = [
        f'{"🧭" if exploratoria else "•"} {_linha_relevancia(relevancia or 0)} '
        f'<a href="{link}">{titulo}</a> — {empresa}'
        for titulo, empresa, link, relevancia, exploratoria in vagas
    ]

    partes: list[list[str]] = []
    parte_atual: list[str] = []
    tamanho_atual = 0
    for linha in linhas:
        if parte_atual and tamanho_atual + len(linha) + 1 > _LIMITE_CHARS_DIGEST:
            partes.append(parte_atual)
            parte_atual, tamanho_atual = [], 0
        parte_atual.append(linha)
        tamanho_atual += len(linha) + 1
    if parte_atual:
        partes.append(parte_atual)

    total_partes = len(partes)
    mensagens = []
    for i, parte in enumerate(partes, start=1):
        cabecalho = f"📋 <b>Digest diário — {rotulo_perfil}</b> ({len(vagas)} vaga(s))"
        if total_partes > 1:
            cabecalho += f" — parte {i}/{total_partes}"
        mensagens.append(cabecalho + "\n\n" + "\n".join(parte))
    return mensagens


def enviar_digest(vagas: list[tuple], rotulo_perfil: str) -> bool:
    """Manda todas as partes do digest em sequência. Só True se TODAS
    confirmarem — ver marcar_digest_enviado em database.py: o chamador só
    limpa a fila com esse retorno True, então falha parcial mantém tudo
    pendente (inclusive parte já enviada com sucesso) pro próximo envio.
    Preferir duplicar uma parte a perder vaga que nunca chegou a notificar."""
    if not vagas:
        return True
    return all(enviar_mensagem(mensagem) for mensagem in montar_digest(vagas, rotulo_perfil))


# ---------------------------------------------------------------------------
# Lista do dia (ver MODO_LISTA_DO_DIA em config.py)
# ---------------------------------------------------------------------------

# Quanto trabalho a inscrição dá, pela fonte. MEDIDO na planilha: 44 das
# 55 inscrições foram na Gupy, a mais demorada (formulário longo e testes);
# Greenhouse/Lever/Ashby (fonte "ATS") pedem nome, e-mail e currículo.
_ESFORCO_POR_FONTE = {
    "ATS": "formulário curto",
    "LinkedIn": "via LinkedIn",
    "Gupy": "Gupy: formulário longo + testes",
    "Solides": "Sólides: formulário",
    "Seja Trainee": "trainee: várias etapas",
    "Glassdoor": "via Glassdoor",
}

_ACAO_INSCREVI = "inscrito"
_ACAO_PULAR = "pulada"


def _prazo_urgente(prazo_iso: str | None, hoje: date, dias: int) -> bool:
    if not prazo_iso:
        return False
    try:
        return 0 <= (date.fromisoformat(prazo_iso) - hoje).days <= dias
    except ValueError:
        return False


def _prazo_vencido(prazo_iso: str | None, hoje: date) -> bool:
    if not prazo_iso:
        return False
    try:
        return date.fromisoformat(prazo_iso) < hoje
    except ValueError:
        return False


def selecionar_lista_do_dia(vagas: list[dict], tamanho: int, dias_urgente: int,
                            hoje: date | None = None,
                            bonus_por_fonte: dict[str, int] | None = None) -> list[dict]:
    """As `tamanho` melhores, na ordem em que vale se inscrever: prazo
    vencendo nos próximos `dias_urgente` dias primeiro, depois a nota somada
    ao bônus do canal (ver BONUS_LISTA_POR_FONTE em config.py). Vaga com
    prazo já vencido sai. `vagas` já chega da mais relevante pra menos (ver
    obter_lista_do_dia), e sorted() é estável."""
    hoje = hoje or date.today()
    bonus_por_fonte = bonus_por_fonte or {}
    abertas = [v for v in vagas if not _prazo_vencido(v.get("prazo_inscricao"), hoje)]
    ordenadas = sorted(
        abertas,
        key=lambda v: (
            not _prazo_urgente(v.get("prazo_inscricao"), hoje, dias_urgente),
            -((v.get("relevancia") or 0) + bonus_por_fonte.get(v.get("site") or "", 0)),
        ),
    )
    return ordenadas[:tamanho]


# Empresa que não diz quem é não tem recrutador pra achar.
_EMPRESAS_SEM_NOME = {"", "confidencial", "nao informado", "não informado", "empresa confidencial"}


def link_recrutador(empresa: str | None) -> str | None:
    """Busca de pessoas do LinkedIn por quem recruta na empresa. MEDIDO no
    Gmail (dez/2026): das entrevistas com gente, a da Pilar veio depois de
    conectar com a recrutadora — falar com quem contrata pesa mais que o
    site da vaga."""
    nome = (empresa or "").strip()
    if nome.lower() in _EMPRESAS_SEM_NOME:
        return None
    termos = f'{nome} (recruiter OR recrutador OR recrutadora OR "talent acquisition")'
    return "https://www.linkedin.com/search/results/people/?keywords=" + quote(termos)


def montar_lista_do_dia(escolhidas: list[dict], total_pendentes: int,
                        titulo: str, meta: int | None = None) -> tuple[str, dict]:
    """Texto e teclado da lista. Função pura — é a parte testada.

    Um botão por ação por vaga, numerados igual à lista. O callback_data
    leva só o id ("ac|i|<id>"): o limite do Telegram é 64 bytes."""
    blocos = []
    teclado = []
    for n, v in enumerate(escolhidas, start=1):
        detalhes = [v.get("local") or "", v.get("modalidade") or ""]
        esforco = _ESFORCO_POR_FONTE.get(v.get("site") or "")
        if esforco:
            detalhes.append(f"⏱ {esforco}")
        linha_detalhes = " · ".join(d for d in detalhes if d and d != "Não informado")

        extras = []
        prazo = v.get("prazo_inscricao")
        if prazo:
            extras.append(f"🗓 até {prazo[8:10]}/{prazo[5:7]}")
        if v.get("lacunas"):
            extras.append(f"⚠️ falta {v['lacunas']}")

        # Uma mensagem só pra lista inteira: um "P&G" ou "<" sem escapar faz
        # o Telegram recusar tudo (parse_mode HTML) e a fila não sai nunca.
        e = lambda t: html.escape(str(t or ""), quote=False)  # noqa: E731
        marcador = "🧭 " if v.get("exploratoria") else ""
        bloco = (
            f"<b>{n}.</b> {marcador}{_linha_relevancia(v.get('relevancia') or 0)}\n"
            f'<a href="{html.escape(v["link"])}">{e(v["titulo"])}</a> — {e(v["empresa"])}\n'
            f"📍 {e(linha_detalhes)}"
        )
        if extras:
            bloco += "\n" + e(" · ".join(extras))
        recrutador = link_recrutador(v.get("empresa"))
        if recrutador:
            bloco += f'\n🔎 <a href="{html.escape(recrutador)}">achar recrutador</a>'
        blocos.append(bloco)
        teclado.append([
            {"text": f"✅ {n} Me inscrevi", "callback_data": f"ac|i|{v['id']}"},
            {"text": f"⏭️ {n} Pular", "callback_data": f"ac|p|{v['id']}"},
        ])

    cabecalho = (
        f"📋 <b>{html.escape(titulo, quote=False)}</b>\n"
        f"{len(escolhidas)} de {total_pendentes} vaga(s) desde a última lista"
    )
    if meta:
        cabecalho += f"\nVá na ordem, de cima pra baixo. Meta: {meta} inscrições."
    restantes = total_pendentes - len(escolhidas)
    rodape = []
    if restantes > 0:
        rodape.append(f"As outras {restantes} estão na planilha.")
    rodape.append(
        "Toque ✅ quando se inscrever — a planilha é atualizada no próximo ciclo do robô (até 3h)."
    )
    texto = cabecalho + "\n\n" + "\n\n".join(blocos) + "\n\n" + "\n".join(rodape)
    return texto, {"inline_keyboard": teclado}


def enviar_lista_do_dia(vagas: list[dict], titulo: str, tamanho: int, dias_urgente: int,
                        bonus_por_fonte: dict[str, int] | None = None,
                        meta: int | None = None) -> bool:
    """True só se a mensagem saiu — o chamador só limpa a fila com True
    (mesma regra do digest: duplicar é aceitável, perder não)."""
    if not vagas:
        return True
    escolhidas = selecionar_lista_do_dia(vagas, tamanho, dias_urgente,
                                         bonus_por_fonte=bonus_por_fonte)
    if not escolhidas:
        # Tudo com prazo vencido: nada pra mandar, fila pode ser limpa.
        return True
    texto, teclado = montar_lista_do_dia(escolhidas, len(vagas), titulo, meta)
    return enviar_mensagem(texto, reply_markup=teclado)


# ---------------------------------------------------------------------------
# Vitrine (ver VITRINE_DIARIA em config.py)
# ---------------------------------------------------------------------------

_EMOJI_MODALIDADE = {"Remoto": "🏠", "Híbrido": "🔀", "Presencial": "🏢"}
_NOTA_ALTA = 9
# Margem sob os 4096 do Telegram: aqui conta o HTML inteiro, links
# incluídos, e o Telegram só conta o texto visível.
_LIMITE_CHARS_VITRINE = 3800


def _esc(texto) -> str:
    return html.escape(str(texto or ""), quote=False)


def _cabecalho_vitrine(vagas: list[dict], titulo: str) -> list[str]:
    """Título e um raio-x do dia: quantas, quantas com nota alta, de que
    jeito (remoto/híbrido/presencial) e de onde vieram."""
    altas = sum(1 for v in vagas if (v.get("relevancia") or 0) >= _NOTA_ALTA)
    resumo = f"{len(vagas)} vaga(s) nova(s)"
    if altas:
        resumo += f" · 🔥 {altas} com nota {_NOTA_ALTA}+"
    linhas = [f"🗞 <b>{_esc(titulo)}</b>", resumo]

    modalidades = Counter(v.get("modalidade") for v in vagas
                          if v.get("modalidade") in _EMOJI_MODALIDADE)
    if modalidades:
        linhas.append(" · ".join(f"{_EMOJI_MODALIDADE[m]} {m} {n}"
                                 for m, n in modalidades.most_common()))

    fontes = Counter(v.get("site") or "outras" for v in vagas).most_common()
    principais, outras = fontes[:3], sum(n for _, n in fontes[3:])
    texto_fontes = " · ".join(f"{_esc(f)} {n}" for f, n in principais)
    if outras:
        texto_fontes += f" · outras {outras}"
    linhas.append(f"📡 {texto_fontes}")
    return linhas


def _local_curto(local: str | None) -> str:
    """'São Paulo, São Paulo, Brazil' (LinkedIn) -> 'São Paulo'."""
    partes = []
    for parte in (local or "").split(","):
        parte = parte.strip()
        if parte and parte.lower() not in ("brazil", "brasil") and parte not in partes:
            partes.append(parte)
    return ", ".join(partes)


def _cartao_vitrine(n: int, v: dict) -> str:
    """Uma vaga em destaque: nota, título com link, onde, como e de onde."""
    modalidade = v.get("modalidade") or ""
    onde = [_local_curto(v.get("local"))]
    if modalidade in _EMOJI_MODALIDADE:
        onde.append(f"{_EMOJI_MODALIDADE[modalidade]} {modalidade}")
    onde.append(v.get("site") or "")
    linha_onde = " · ".join(d for d in onde if d and d != "Não informado")

    marcador = "🧭 " if v.get("exploratoria") else ""
    cartao = (
        f"<b>{n}.</b> {marcador}{_linha_relevancia(v.get('relevancia') or 0)}\n"
        f'<a href="{html.escape(v["link"])}">{_esc(v["titulo"])}</a> — {_esc(v["empresa"])}'
    )
    if linha_onde:
        cartao += f"\n📍 {_esc(linha_onde)}"
    extras = []
    prazo = v.get("prazo_inscricao")
    if prazo:
        extras.append(f"🗓 até {prazo[8:10]}/{prazo[5:7]}")
    if v.get("lacunas"):
        extras.append(f"⚠️ falta {v['lacunas']}")
    if extras:
        cartao += "\n" + _esc(" · ".join(extras))
    return cartao


def _linha_curta_vitrine(v: dict) -> str:
    icone = _EMOJI_MODALIDADE.get(v.get("modalidade") or "", "")
    sufixo = f" {icone}" if icone else ""
    return (
        f"• <b>{v.get('relevancia') or 0}</b> "
        f'<a href="{html.escape(v["link"])}">{_esc(v["titulo"])}</a> — {_esc(v["empresa"])}{sufixo}'
    )


def montar_vitrine(vagas: list[dict], titulo: str, destaques: int, max_linhas: int,
                   hoje: date | None = None, proxima: str | None = None) -> tuple[str, dict]:
    """Texto e teclado da vitrine. Função pura — é a parte testada.

    `vagas` chega da melhor pra pior (ver obter_vitrine). As `destaques`
    primeiras viram cartão com botão ⏭️; as `max_linhas` seguintes, uma
    linha cada; o resto só é contado. Vaga com prazo vencido não entra.
    `proxima` é o próximo horário de inscrição já por extenso."""
    hoje = hoje or date.today()
    abertas = [v for v in vagas if not _prazo_vencido(v.get("prazo_inscricao"), hoje)]
    topo = abertas[:destaques]
    curtas = abertas[destaques:destaques + max_linhas]

    def _montar() -> str:
        partes = ["\n".join(_cabecalho_vitrine(abertas, titulo))]
        if topo:
            partes.append("🔥 <b>Destaques</b>")
            partes.extend(_cartao_vitrine(n, v) for n, v in enumerate(topo, start=1))
        if curtas:
            partes.append("👀 <b>Mais vagas</b>\n" + "\n".join(_linha_curta_vitrine(v) for v in curtas))
        rodape = []
        fora = len(abertas) - len(topo) - len(curtas)
        if fora > 0:
            rodape.append(f"+{fora} na planilha.")
        if proxima:
            rodape.append(f"📅 Próxima lista de inscrição: {html.escape(proxima, quote=False)}")
        if topo:
            rodape.append("⏭️ tira a vaga da próxima lista. As outras entram nela sozinhas.")
        if rodape:
            partes.append("\n".join(rodape))
        return "\n\n".join(partes)

    texto = _montar()
    # Dia cheio: corta primeiro as linhas curtas, depois os cartões — a
    # mensagem tem que sair inteira, senão o Telegram recusa tudo.
    while len(texto) > _LIMITE_CHARS_VITRINE and (curtas or len(topo) > 1):
        if curtas:
            curtas.pop()
        else:
            topo.pop()
        texto = _montar()

    botoes = [{"text": f"⏭️ {n}", "callback_data": f"ac|p|{v['id']}"}
              for n, v in enumerate(topo, start=1)]
    teclado = [botoes[i:i + 3] for i in range(0, len(botoes), 3)]
    return texto, {"inline_keyboard": teclado}


def enviar_vitrine(vagas: list[dict], titulo: str, destaques: int, max_linhas: int,
                   proxima: str | None = None, hoje: date | None = None) -> bool:
    """True se saiu, ou se não havia o que mandar (tudo com prazo vencido).
    `hoje` é o dia de Brasília: o runner roda em UTC, que vira o dia às 21h."""
    hoje = hoje or date.today()
    if not any(not _prazo_vencido(v.get("prazo_inscricao"), hoje) for v in vagas):
        return True
    texto, teclado = montar_vitrine(vagas, titulo, destaques, max_linhas, hoje, proxima)
    return enviar_mensagem(texto, reply_markup=teclado if teclado["inline_keyboard"] else None)


def _parsear_acao(data: str) -> tuple[str, str] | None:
    """'ac|i|<id>' -> (id, "inscrito"); 'ac|p|<id>' -> (id, "pulada");
    qualquer outra coisa -> None. Função pura."""
    partes = (data or "").split("|")
    if len(partes) != 3 or partes[0] != "ac" or not partes[2] or partes[2] == "-":
        return None
    acao = {"i": _ACAO_INSCREVI, "p": _ACAO_PULAR}.get(partes[1])
    return (partes[2], acao) if acao else None


def _teclado_apos_acao(teclado: dict, job_id: str, acao: str) -> dict:
    """Troca a linha de botões da vaga por um botão só, de confirmação e
    sem efeito ("ac|ok|-"); as outras linhas ficam como estavam. Na
    vitrine, uma linha tem botões de várias vagas: aí só o botão da vaga
    vira confirmação."""
    emoji = "✅" if acao == _ACAO_INSCREVI else "⏭️"
    novas_linhas = []
    for linha in (teclado or {}).get("inline_keyboard", []):
        dados = [b.get("callback_data", "") for b in linha]
        if not any(d.endswith(f"|{job_id}") for d in dados):
            novas_linhas.append(linha)
        elif all(d.endswith(f"|{job_id}") for d in dados):
            numero = (linha[0].get("text", "").split() + ["", ""])[1]
            rotulo = "inscrição registrada" if acao == _ACAO_INSCREVI else "pulada"
            novas_linhas.append([{"text": f"{emoji} {numero} {rotulo}", "callback_data": "ac|ok|-"}])
        else:
            novas_linhas.append([
                {"text": f"✓ {(b.get('text', '').split() + ['', ''])[1]}", "callback_data": "ac|ok|-"}
                if d.endswith(f"|{job_id}") else b
                for b, d in zip(linha, dados)
            ])
    return {"inline_keyboard": novas_linhas}


def _chamar_api_telegram(metodo: str, payload: dict) -> dict | None:
    """POST genérico pra método da Bot API além de sendMessage — usado só
    pelo fluxo de feedback (getUpdates/answerCallbackQuery/
    editMessageReplyMarkup). Mesmo tratamento de erro de enviar_mensagem
    (nunca loga token nem URL — ver comentário lá), sem duplicar o bloco
    try/except em cada método novo."""
    if not TELEGRAM_BOT_TOKEN:
        return None

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{metodo}"
    try:
        resposta = requests.post(url, data=payload, timeout=10)
        resposta.raise_for_status()
        return resposta.json()
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        motivo = e.response.reason if e.response is not None else "sem detalhe"
        logger.error(f"Erro ao chamar Telegram {metodo}: HTTP {status} ({motivo})")
        return None
    except requests.RequestException as e:
        logger.error(
            f"Erro ao chamar Telegram {metodo}: {type(e).__name__} "
            "(falha de conexão, sem resposta do servidor)"
        )
        return None


def _parsear_callback_data(data: str) -> tuple[str, str] | None:
    """Extrai (job_id, feedback) de um callback_data no formato
    'fb|1|<id>' (positivo) / 'fb|0|<id>' (negativo) — None quando não
    reconhece o formato (ex: o botão de confirmação 'fb|ok|-' que substitui
    o teclado original depois de registrado, ou qualquer callback_data que
    não seja deste projeto). Função pura, separada da chamada de rede de
    propósito — é a parte que vale a pena testar sem mockar HTTP."""
    partes = (data or "").split("|")
    if len(partes) != 3 or partes[0] != "fb" or partes[1] not in ("1", "0"):
        return None
    return partes[2], ("positivo" if partes[1] == "1" else "negativo")


_OFFSET_CHAVE = "telegram_update_offset"


def processar_feedback_pendente(ao_registrar_acao=None):
    """Consome os cliques em 👍/👎 desde o último ciclo. Sem webhook, sem
    servidor próprio — o cron de 3 em 3 horas do projeto (ver
    .github/workflows/jobradar.yml) já FAZ o papel de polling: cada
    execução pergunta ao Telegram "o que mudou desde a última vez que eu
    perguntei" via getUpdates, processa, e segue pro ciclo de busca normal.
    Mesma filosofia de custo zero de infraestrutura do resto do projeto.

    Também consome os botões da lista do dia ("✅ Me inscrevi"/"⏭️ Pular"):
    grava a situação no banco e chama `ao_registrar_acao(job_id, acao)` —
    é o main.py que leva isso pra planilha, pra este módulo não depender do
    exporter.

    offset fica salvo em metadados (mesma tabela chave/valor do heartbeat/
    digest/rodízio de termos): getUpdates com offset=N+1 confirma pro
    próprio Telegram que tudo até N já foi visto — sem isso, o mesmo
    clique seria reprocessado em todo ciclo daqui pra frente.
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return

    payload = {
        "timeout": 0,  # short poll -- só pergunta "tem algo pendente agora", não fica esperando
        "limit": 100,
        "allowed_updates": json.dumps(["callback_query"]),
    }
    offset_salvo = obter_metadado(_OFFSET_CHAVE)
    if offset_salvo:
        payload["offset"] = str(int(offset_salvo) + 1)

    resultado = _chamar_api_telegram("getUpdates", payload)
    if resultado is None or not resultado.get("ok"):
        return

    updates = resultado.get("result", [])
    if not updates:
        return

    maior_update_id = None
    # Vários cliques na mesma lista no mesmo ciclo chegam cada um com o
    # teclado ORIGINAL (a mensagem só é editada aqui). Sem guardar o
    # teclado já editado, o segundo clique desfaria a confirmação do
    # primeiro.
    teclados_editados: dict = {}
    for update in updates:
        update_id = update.get("update_id")
        if update_id is not None:
            maior_update_id = update_id if maior_update_id is None else max(maior_update_id, update_id)

        callback = update.get("callback_query")
        if not callback:
            continue

        # Só processa callback do chat configurado -- mesmo escopo de "bot
        # de uso pessoal, um chat só" que o resto do projeto assume.
        mensagem = callback.get("message") or {}
        chat_id = str((mensagem.get("chat") or {}).get("id", ""))
        if not chat_id or chat_id != str(TELEGRAM_CHAT_ID):
            continue

        acao_lista = _parsear_acao(callback.get("data", ""))
        if acao_lista is not None:
            job_id, acao = acao_lista
            definir_situacao(job_id, acao)
            if ao_registrar_acao is not None:
                ao_registrar_acao(job_id, acao)
            _chamar_api_telegram("answerCallbackQuery", {
                "callback_query_id": callback["id"],
                "text": "Inscrição registrada" if acao == _ACAO_INSCREVI else "Pulada",
            })
            message_id = mensagem.get("message_id")
            if message_id:
                atual = teclados_editados.get(message_id) or mensagem.get("reply_markup") or {}
                novo = _teclado_apos_acao(atual, job_id, acao)
                teclados_editados[message_id] = novo
                _chamar_api_telegram("editMessageReplyMarkup", {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "reply_markup": json.dumps(novo),
                })
            continue

        parseado = _parsear_callback_data(callback.get("data", ""))
        if parseado is not None:
            job_id, feedback = parseado
            definir_feedback(job_id, feedback)
            emoji = "👍" if feedback == "positivo" else "👎"
            texto_toast = f"Registrado: {emoji}"
            # Substitui o teclado por um botão único, não-funcional de
            # propósito (callback_data "fb|ok|-" nunca bate no parser acima)
            # -- dá confirmação visual e evita clique duplicado mudando o
            # valor sem querer.
            novo_teclado = {"inline_keyboard": [[{"text": f"✅ Registrado: {emoji}", "callback_data": "fb|ok|-"}]]}
        else:
            texto_toast = "Já registrado."
            novo_teclado = None

        _chamar_api_telegram("answerCallbackQuery", {
            "callback_query_id": callback["id"],
            "text": texto_toast,
        })

        if novo_teclado is not None and mensagem.get("message_id"):
            _chamar_api_telegram("editMessageReplyMarkup", {
                "chat_id": chat_id,
                "message_id": mensagem["message_id"],
                "reply_markup": json.dumps(novo_teclado),
            })

    if maior_update_id is not None:
        definir_metadado(_OFFSET_CHAVE, str(maior_update_id))