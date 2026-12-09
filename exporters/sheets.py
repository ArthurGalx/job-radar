"""Export das vagas aprovadas pra uma planilha do Google Sheets.

Canal EXTRA, paralelo ao Telegram: a notificação continua sendo o caminho
principal (vaga boa some rápido, e o Telegram é o que chega no celular na
hora), e a planilha é onde a vaga vira lista de trabalho — dá pra filtrar,
ordenar, anotar em que fase da candidatura está, sem depender de rolar o
histórico do chat.

Escrita via Apps Script publicado como web app (código em
docs/planilha_apps_script.gs), não via API do Google Cloud: evita projeto
no GCP, service account e JSON de credencial pra uma integração que só
precisa de "append de uma linha". O custo dessa escolha é que a URL do web
app é, na prática, uma credencial — quem tem a URL escreve na planilha —
daí ela vir de secret e o Apps Script ainda exigir SHEETS_TOKEN no corpo
do POST.

REGRA DE OURO: falha aqui NUNCA pode derrubar o ciclo nem impedir que a
vaga seja notificada/salva. O projeto inteiro é construído em cima de
"nunca marcar como vista sem confirmar que a notificação saiu" (ver
main.py); a planilha é o oposto disso — best-effort, loga e segue. Por
isso exportar_vaga() devolve bool mas nenhum chamador é obrigado a olhar.
"""

from datetime import datetime, timezone

import requests

from config import SHEETS_WEBHOOK_URL, SHEETS_TOKEN
from logger import get_logger

logger = get_logger()

# Ordem das colunas na planilha. Vive aqui (e não só no Apps Script) porque
# é o Python que monta a linha; o script do lado do Google só recebe o
# dicionário e escreve na ordem que ESTA lista define, enviada junto no
# payload. Sem isso, acrescentar um campo exigiria editar o script dentro
# da planilha de novo — e o script publicado é a parte mais chata de
# atualizar (precisa republicar o deployment).
COLUNAS = [
    "encontrada_em",
    "perfil",
    "canal",
    "titulo",
    "empresa",
    "local",
    "modalidade",
    "senioridade",
    "relevancia",
    "motivo",
    "fonte",
    "publicado_em",
    # Data-limite de inscrição em ISO (ordena na planilha; ver
    # Job.prazo_inscricao). Só programa de trainee e vaga da Gupy
    # costumam ter — nas outras fica vazia.
    "prazo_inscricao",
    "link",
    # NÃO existe coluna de acompanhamento aqui — `etapa` e
    # `data_inscricao` são do usuário, criadas e validadas pelo Apps Script
    # (configurarAcompanhamento em docs/planilha_apps_script.gs). O robô
    # não escreve nelas. Histórico: havia uma coluna `situacao`,
    # nascendo sempre como "não avaliada". O usuário criou as dele na
    # própria planilha — "Fiz inscrição?", "Respondeu?", "Negou",
    # "Aceitou?" — que são checkbox e descrevem o funil melhor do que um
    # campo de texto livre que o robô nunca atualizava. Duas colunas pro
    # mesmo fim, uma delas sempre com o mesmo valor, é ruído.
    #
    # A coluna `situacao` do BANCO continua existindo (ver
    # _garantir_coluna_situacao em database/database.py): é herança do
    # projeto original, também nunca usada de fato, e removê-la exigiria
    # migração de schema sem ganho nenhum.

    # Só preenchida em vaga que passou do LIMIAR_CARTA numa fonte com
    # descrição disponível (ver FONTES_COM_DESCRICAO e main.py) — nas
    # outras fica vazia. É o texto do anúncio, que o card de busca não traz
    # e sem o qual não dá pra escrever candidatura personalizada.
    "descricao",
    # O que a vaga pede e falta no currículo (ver Job.encaixe e
    # REQUISITOS_QUE_TEM em config.py), separado por vírgula; vazio sem
    # descrição. Dá pra contar na planilha qual falta trava mais
    # candidatura. Dez/2026: saiu o "tem" — o que você já tem não pede
    # ação, e a planilha precisava de menos coluna.
    "lacunas",
]

# A versão antiga do Apps Script grava as colunas POR POSIÇÃO, e a planilha
# do usuário tem as colunas dele logo depois de "descricao" ("Fiz
# inscrição?", "Negou"...). MEDIDO (dez/2026): "tem" e "lacunas" caíam
# dentro dessas caixinhas. O que vem depois de "descricao" vai em "extras",
# que só a versão nova lê — e ela grava por nome (ver doPost).
_SO_POR_NOME = ["lacunas"]
_COLUNAS_POR_POSICAO = [c for c in COLUNAS if c not in _SO_POR_NOME]


def montar_linha(
    job,
    perfil_nome: str,
    canal: str,
    motivo: str,
    exploratoria: bool = False,
    descricao: str = "",
) -> dict:
    """Traduz um Job na linha que vai pra planilha.

    Função pura (não faz rede, não lê config) de propósito: é a parte que
    tem regra de verdade e a que dá pra testar sem tocar no Google.

    `canal` é "imediata" ou "digest" — o mesmo corte que decide se a vaga
    vira mensagem na hora ou entra na fila do resumo diário (ver
    LIMIAR_DIGEST_IMEDIATO). Vai pra planilha porque é a informação que
    some no Telegram: no chat dá pra ver que chegou, não POR QUE chegou
    daquele jeito.
    """
    _, lacunas = job.encaixe()
    return {
        # Data em que o RADAR achou a vaga (UTC, como o resto do projeto —
        # o workflow roda em UTC). Diferente de publicado_em, que é o que a
        # FONTE anunciou e vem em formato livre (ver Job.publicado_em).
        "encontrada_em": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M"),
        "perfil": perfil_nome,
        "canal": f"{canal} (exploratória)" if exploratoria else canal,
        "titulo": job.titulo,
        "empresa": job.empresa,
        "local": job.local,
        "modalidade": job.modalidade,
        "senioridade": job.senioridade,
        "relevancia": job.relevancia,
        "motivo": motivo,
        "fonte": job.site,
        "publicado_em": job.publicado_em,
        "prazo_inscricao": job.prazo_inscricao,
        "link": job.link,
        "descricao": descricao,
        "lacunas": ", ".join(lacunas),
    }


def exportar_vaga(
    job,
    perfil_nome: str,
    canal: str,
    motivo: str,
    exploratoria: bool = False,
    descricao: str = "",
) -> bool:
    """Manda uma vaga pra planilha. Devolve False (sem levantar exceção) em
    qualquer falha — inclusive quando o export nem está configurado."""
    if not SHEETS_WEBHOOK_URL or not SHEETS_TOKEN:
        return False

    payload = {
        "token": SHEETS_TOKEN,
        "colunas": _COLUNAS_POR_POSICAO,
        "extras": _SO_POR_NOME,
        "linha": montar_linha(job, perfil_nome, canal, motivo, exploratoria, descricao),
    }

    try:
        resposta = requests.post(SHEETS_WEBHOOK_URL, json=payload, timeout=15)
        resposta.raise_for_status()
        return True
    # Mesma disciplina de log do notifier/telegram.py: NUNCA logar `str(e)`
    # nem a URL — a mensagem de erro do requests inclui a URL completa, e
    # aqui ela é justamente o segredo que dá escrita na planilha. O log vai
    # pro stdout do GitHub Actions, visível em qualquer execução.
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        logger.error(f"Erro ao exportar vaga pra planilha: HTTP {status}")
        return False
    except requests.RequestException as e:
        logger.error(
            f"Erro ao exportar vaga pra planilha: {type(e).__name__} "
            "(falha de conexão, sem resposta do servidor)"
        )
        return False


# Colunas que os botões da lista do dia preenchem (ver
# processar_feedback_pendente em notifier/telegram.py). "etapa" e
# "data_inscricao" são as do acompanhamento (configurarAcompanhamento no
# Apps Script); "Fiz inscrição?" e "Não gostei" são checkboxes que o
# usuário criou e já usava à mão. Coluna que não existir na planilha é
# ignorada pelo Apps Script — nada é criado por isso.
def valores_da_acao(acao: str, hoje_iso: str) -> dict:
    """O que gravar na linha da vaga para cada botão. Função pura."""
    if acao == "inscrito":
        return {"etapa": "inscrito", "data_inscricao": hoje_iso, "Fiz inscrição?": True}
    if acao == "pulada":
        return {"Não gostei": True}
    return {}


def atualizar_vaga(link: str, valores: dict) -> bool:
    """Atualiza a linha da vaga (achada pelo link) com `valores`. Mesma
    regra de ouro do export: best-effort, nunca levanta exceção.

    Precisa do Apps Script com a ação "atualizar" (docs/
    planilha_apps_script.gs, dez/2026). O script antigo responde erro e não
    escreve nada — não cria linha nova por engano."""
    if not SHEETS_WEBHOOK_URL or not SHEETS_TOKEN or not link or not valores:
        return False

    payload = {"token": SHEETS_TOKEN, "acao": "atualizar", "link": link, "valores": valores}
    try:
        resposta = requests.post(SHEETS_WEBHOOK_URL, json=payload, timeout=15)
        resposta.raise_for_status()
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        logger.error(f"Erro ao atualizar vaga na planilha: HTTP {status}")
        return False
    except requests.RequestException as e:
        logger.error(f"Erro ao atualizar vaga na planilha: {type(e).__name__}")
        return False

    try:
        corpo = resposta.json()
    except ValueError:
        corpo = {}
    if not corpo.get("ok"):
        # A mensagem de erro vem do próprio Apps Script ("link não
        # encontrado", "token inválido") — não carrega URL nem token.
        logger.warning(
            f"Planilha não atualizou a vaga: {corpo.get('erro', 'resposta inesperada')} "
            "(o Apps Script publicado tem a ação 'atualizar'?)"
        )
        return False
    return True


def _post_acao(acao: str, timeout: int) -> dict | None:
    """POST de uma ação sem dados de vaga ("agenda", "arquivar"). Devolve o
    corpo da resposta só se ela veio com ok; None em qualquer falha, sem
    levantar (mesma regra de ouro do resto do módulo). Nunca loga URL."""
    if not SHEETS_WEBHOOK_URL or not SHEETS_TOKEN:
        return None
    try:
        resposta = requests.post(
            SHEETS_WEBHOOK_URL, json={"token": SHEETS_TOKEN, "acao": acao}, timeout=timeout
        )
        resposta.raise_for_status()
        corpo = resposta.json()
    except requests.HTTPError as e:
        status = e.response.status_code if e.response is not None else None
        logger.warning(f"Planilha: ação '{acao}' falhou (HTTP {status}).")
        return None
    except (requests.RequestException, ValueError) as e:
        logger.warning(f"Planilha: ação '{acao}' falhou ({type(e).__name__}).")
        return None
    if not isinstance(corpo, dict) or not corpo.get("ok"):
        erro = corpo.get("erro", "resposta inesperada") if isinstance(corpo, dict) else "resposta inesperada"
        logger.warning(
            f"Planilha: ação '{acao}' recusada: {erro} "
            "(o Apps Script publicado é a versão nova?)"
        )
        return None
    return corpo


def parsear_sessoes(corpo: dict) -> list[datetime] | None:
    """Início de cada horário de inscrição da resposta da ação "agenda".
    None se a resposta não tiver o formato esperado. Função pura."""
    sessoes = corpo.get("sessoes")
    if not isinstance(sessoes, list):
        return None
    inicios = []
    for sessao in sessoes:
        try:
            inicio = datetime.fromisoformat(str(sessao["inicio"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if inicio.tzinfo is None:
            continue
        inicios.append(inicio)
    return inicios


def sessoes_de_inscricao() -> list[datetime] | None:
    """Horários de inscrição na agenda do usuário (de ontem a daqui a 2
    dias), lidos pelo Apps Script. Lista vazia = não tem horário marcado;
    None = não deu pra ler a agenda (quem chama usa o horário padrão)."""
    corpo = _post_acao("agenda", timeout=30)
    return parsear_sessoes(corpo) if corpo is not None else None


def arquivar_antigas() -> bool:
    """Pede ao Apps Script pra mover as vagas velhas ou já decididas pra
    aba "Arquivo" (ver arquivarAntigas no .gs). Best-effort."""
    corpo = _post_acao("arquivar", timeout=120)
    if corpo is None:
        return False
    logger.info(
        f"Planilha enxugada: {corpo.get('movidas', 0)} vaga(s) foram pro Arquivo, "
        f"{corpo.get('ficaram', 0)} ficaram na aba principal."
    )
    return True
