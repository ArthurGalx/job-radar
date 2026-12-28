
import argparse
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone

from config import (
    MODO_LISTA_DO_DIA,
    TAMANHO_LISTA_DO_DIA,
    DIAS_PRAZO_URGENTE,
    ANTECEDENCIA_LISTA_HORAS,
    BONUS_LISTA_POR_FONTE,
    META_INSCRICOES_POR_SESSAO,
    SESSOES_PADRAO,
    VITRINE_DESTAQUES,
    VITRINE_DIARIA,
    VITRINE_HORA_LOCAL,
    VITRINE_MAX_LINHAS,
    DIGEST_HORA_UTC,
    FONTES_COM_DESCRICAO,
    INTERVALO_MINUTOS,
    LIMIAR_DIGEST_IMEDIATO,
    NOTA_MINIMA,
)
from database.database import (
    BancoVazioSuspeito,
    definir_metadado,
    iniciar_db,
    ja_vista,
    marcar_digest_enviado,
    obter_metadado,
    obter_link,
    obter_lista_do_dia,
    obter_vagas_pendentes_digest,
    obter_vitrine,
    salvar_vaga,
)
from notifier.telegram import (
    enviar_digest,
    enviar_lista_do_dia,
    enviar_mensagem,
    enviar_vitrine,
    notificar_vaga,
    notificar_vaga_exploratoria,
    processar_feedback_pendente,
)
from exporters.sheets import (
    arquivar_antigas,
    atualizar_vaga,
    exportar_vaga,
    sessoes_de_inscricao,
    valores_da_acao,
)
from job import _normalizar, anuncio_em_portugues
from scrapers.descricao_gupy import buscar_descricao as descricao_gupy, buscar_endereco, buscar_prazo
from scrapers.descricao_solides import buscar_descricao as descricao_solides
from scrapers.descricao_linkedin import buscar_descricao as descricao_linkedin
from utils.geo import distancia_de_coordenadas, distancia_km
from perfis import FREQUENCIA_ALTA, PERFIS, Perfil
from utils.filtro import filtrar_vagas
from utils.sessoes import (
    DIAS_DA_SEMANA,
    descrever_sessao,
    proxima_sessao,
    sessao_da_vez,
    sessoes_padrao,
    tem_sessao_no_dia,
)
from logger import get_logger

logger = get_logger()

# Abaixo disso, zero aprovação é normal (fonte pequena, termo raro). O caso
# que importa é volume grande sem nada aproveitável — ver o aviso no funil.
_MIN_BRUTAS_DIAGNOSTICO = 30


def _medir_distancia(vaga) -> float | None:
    """Distância da vaga até onde o usuário mora, pra descontar no score o
    deslocamento (ver utils/geo.py e _PESO_DISTANCIA_* em job.py).

    O card de busca só diz a cidade, e "São Paulo - SP" pode ser tanto 2 km
    quanto 25 km de casa. Nas fontes que expõem o endereço completo na
    página da vaga (hoje só a Gupy), vale uma requisição a mais pra medir de
    verdade — mas só quando há deslocamento (vaga remota não desconta nada)
    e só depois da vaga ter passado no filtro, que é o que mantém isso em
    poucas requisições por ciclo.
    """
    modalidade = _normalizar(vaga.modalidade)
    if modalidade in ("remoto", "remota", "remote"):
        return None

    # Coordenada publicada pela fonte vence qualquer estimativa (hoje só o
    # InfoJobs publica — ver Job.coordenadas). Ela também RESOLVE o caso da
    # modalidade não declarada: vaga com endereço físico publicado exige
    # deslocamento, disse ela isso ou não. Sem coordenada, modalidade
    # desconhecida continua sem medição — não dá pra inventar.
    if vaga.coordenadas is not None:
        return distancia_de_coordenadas(vaga.coordenadas)

    if modalidade not in ("presencial", "hibrido"):
        return None

    texto_local = vaga.local
    if vaga.site in FONTES_COM_DESCRICAO:
        endereco = buscar_endereco(vaga.link)
        if endereco:
            texto_local = endereco

    return distancia_km(texto_local, vaga.modalidade)


# Cada fonte guarda a descrição num lugar diferente do JSON da página;
# quem sabe disso é o módulo dela (ver scrapers/descricao_*.py). Aqui só
# se escolhe qual chamar.
_BUSCADORES_DESCRICAO = {
    "Gupy": descricao_gupy,
    "Solides": descricao_solides,
    "LinkedIn": descricao_linkedin,
}


def _enriquecer_vaga(vaga) -> None:
    """Preenche descrição e distância ANTES do score (ver filtrar_vagas).

    Roda só nas vagas que já passaram no filtro — algo entre 10 e 20 por
    ciclo, contra as centenas de páginas que a busca abre. É o que permite
    pontuar_relevancia continuar sendo função pura: quando ela roda, tudo
    que precisa de rede já está no objeto.
    """
    buscador = _BUSCADORES_DESCRICAO.get(vaga.site)
    if buscador is not None:
        vaga.descricao = buscador(vaga.link)

    # Prazo de inscrição: a Gupy é a única fonte com campo estruturado
    # (registerEndDate). O Seja Trainee extrai do texto no próprio scraper,
    # e as outras não informam. Sem requisição extra — o cache de
    # descricao_comum já tem a página baixada.
    if vaga.site == "Gupy":
        vaga.prazo_inscricao = buscar_prazo(vaga.link)

    vaga.distancia_km = _medir_distancia(vaga)


def _abaixo_da_nota_minima(vaga, perfil: Perfil, exploratoria: bool = False) -> bool:
    """Vaga nova abaixo de NOTA_MINIMA: salva como vista (pra não ser
    reavaliada — e reenriquecida — todo ciclo), sem notificar nem exportar.
    Ver NOTA_MINIMA em config.py pro número que justifica o corte."""
    if vaga.relevancia >= NOTA_MINIMA:
        return False
    salvar_vaga(vaga, perfil_chave=perfil.chave, exploratoria=exploratoria)
    logger.info(
        f"[{perfil.nome}] Abaixo da nota mínima ({vaga.relevancia}/10 < {NOTA_MINIMA}), "
        f"fora da lista: {vaga.titulo} - {vaga.empresa}"
    )
    return True


def _e_imediata(vaga) -> bool:
    """Notificação na hora: nota no limiar e vaga não antiga. MEDIDO: vaga com Job.publicacao_antiga
    (publicado_em "há X meses/anos") nunca vai pra notificação imediata,
    mesmo com nota alta — nota mede "bate com o que você procura", não "é
    recente". Não é descartada, só vai pro digest em lote."""
    if MODO_LISTA_DO_DIA:
        # Nada sai na hora: tudo vai pra lista do dia (ver config.py).
        return False
    return vaga.relevancia >= LIMIAR_DIGEST_IMEDIATO and not vaga.publicacao_antiga


def _registrar_acao_na_planilha(job_id: str, acao: str) -> None:
    """Botão da lista do dia -> linha da vaga na planilha. Best-effort: o
    banco já foi atualizado; falha aqui só loga (ver atualizar_vaga)."""
    link = obter_link(job_id)
    if not link:
        logger.warning(f"Ação '{acao}' de vaga que não está no banco (id {job_id[:8]}…) — ignorada.")
        return
    if atualizar_vaga(link, valores_da_acao(acao, _data_local().isoformat())):
        logger.info(f"Planilha atualizada: {acao} — {link}")


# O projeto inteiro trabalha em UTC (o runner do GitHub Actions roda em
# UTC), e isso está certo pra tudo que é interno — dedup, offset de rodízio,
# heartbeat. A cadência "uma vez por dia" é a exceção: ela é uma promessa
# feita ao USUÁRIO, que vive em Brasília, então o "dia" tem que ser o dele.
#
# MEDIDO na prática: com a janela de execução das 08h às 23h de Brasília
# (11:00-02:00 UTC), o primeiro ciclo de cada dia UTC é o das 02:00 UTC —
# ou seja, o das 23h da noite anterior em Brasília. Em dia UTC, o perfil
# internacional cairia sempre no ciclo da noite; em dia local, cai no
# primeiro da manhã, que é o que "uma vez por dia" quer dizer pra quem lê
# a notificação.
_FUSO_BRASILIA = timezone(timedelta(hours=-3))


def _data_local() -> date:
    return datetime.now(_FUSO_BRASILIA).date()


def _perfil_ja_rodou_hoje(perfil: Perfil) -> bool:
    """Só pra perfil marcado com uma_vez_por_dia (ver perfis.py).

    A data fica em metadados (mesma tabela do heartbeat e do rodízio de
    termos), então sobrevive entre execuções do GitHub Actions — cada run é
    uma máquina nova.
    """
    return obter_metadado(f"perfil_ultimo_dia_{perfil.chave}") == _data_local().isoformat()


def _fontes_baixa_frequencia_ja_rodaram_hoje(perfil: Perfil) -> bool:
    chave = f"baixa_frequencia_ultimo_dia_{perfil.chave}"
    return obter_metadado(chave) == date.today().isoformat()


# Não é mais uma lista fixa construída uma vez: os scrapers recebem só o
# BLOCO de termos do ciclo atual (ver _proximo_bloco_termos), e a lista de
# QUAIS fontes entram também varia por ciclo (fonte de baixa frequência só
# entra na primeira execução do dia) — então precisam ser (re)criados a
# cada ciclo, não guardados numa constante de módulo. Cada perfil tem sua
# própria chave de metadados (sufixo perfil.chave), pra rodar dois perfis
# na mesma execução sem um pisar na cadência do outro.
def _construir_scrapers(perfil: Perfil, termos_busca: list[str]):
    rodar_baixa_frequencia = not _fontes_baixa_frequencia_ja_rodaram_hoje(perfil)

    scrapers = [
        definicao.classe(termos_busca=termos_busca, **definicao.kwargs_extras)
        for definicao in perfil.definicao_scrapers
        if definicao.frequencia == FREQUENCIA_ALTA or rodar_baixa_frequencia
    ]

    if rodar_baixa_frequencia:
        # Marca ANTES de rodar (não depois): mesmo que uma fonte de baixa
        # frequência falhe nesse ciclo, ela "rodou" no sentido de já ter
        # sido tentada hoje — não deve ser tentada de novo no ciclo
        # seguinte só porque deu erro. Falha individual já é tratada e
        # logada normalmente em ciclo_de_busca(), como qualquer scraper.
        definir_metadado(f"baixa_frequencia_ultimo_dia_{perfil.chave}", date.today().isoformat())

    return scrapers


def _proximo_bloco_termos(perfil: Perfil) -> list[str]:
    """Rodízio: cada ciclo pega um BLOCO fixo (perfil.termos_por_ciclo) de
    perfil.termos_busca, começando de onde o ciclo anterior parou, e avança
    — volta pro início quando chega no fim da lista. A posição fica salva
    no jobs.db (tabela metadados, chave com sufixo do perfil — dois perfis
    rotacionam de forma independente), então sobrevive entre execuções do
    GitHub Actions (cada run é uma máquina nova).

    Isso é o que desacopla custo por ciclo do tamanho da lista de termos:
    lista grande leva mais ciclos pra cobrir tudo, mas cada ciclo individual
    continua custando o mesmo. Sem isso, dobrar a lista de termos dobrava o
    tempo de TODO ciclo.
    """
    total = len(perfil.termos_busca)
    if total == 0:
        return []

    tamanho_bloco = min(perfil.termos_por_ciclo, total)

    chave_offset = f"termos_offset_{perfil.chave}"
    offset_salvo = obter_metadado(chave_offset)
    # % total protege contra a lista ter encolhido desde o último ciclo
    # (termo removido do config.py) — sem isso, um offset salvo maior que o
    # tamanho atual da lista quebraria o acesso por índice abaixo.
    offset = int(offset_salvo) % total if offset_salvo else 0

    bloco = [perfil.termos_busca[(offset + i) % total] for i in range(tamanho_bloco)]

    definir_metadado(chave_offset, str((offset + tamanho_bloco) % total))

    return bloco


def _enviar_heartbeat_diario(
    perfil: Perfil, total_novas: int, scrapers_com_problema: list[str], total_fontes: int
):
    """No máximo 1 mensagem por dia (por perfil) confirmando que o ciclo
    rodou.

    O alerta de saúde só dispara quando ≥50% das fontes falha — mas se o
    workflow parar de rodar por completo (cron desabilitado pelo GitHub
    Actions por inatividade do repositório, erro de config, etc.), não
    existe ALERTA NENHUM disso: silêncio no Telegram fica idêntico a "rodou
    e não achou vaga nova". O heartbeat fecha essa lacuna — se ele parar de
    chegar um dia, o problema é o workflow não estar rodando, não a busca
    não ter achado nada. Por perfil: silêncio só do perfil Internacional
    (por exemplo) fica visível mesmo com o perfil Brasil rodando normal.

    A data do último envio fica salva no próprio jobs.db (tabela
    metadados), então sobrevive entre execuções do GitHub Actions (cada
    run é uma máquina nova) e não manda duplicado se o workflow rodar mais
    de uma vez no mesmo dia (cron normal ou workflow_dispatch manual).
    """
    chave = f"heartbeat_ultimo_dia_{perfil.chave}"
    hoje = date.today().isoformat()
    if obter_metadado(chave) == hoje:
        return

    hora_brasilia = datetime.now(timezone.utc).strftime("%H:%M UTC")
    if scrapers_com_problema:
        status = f"{len(scrapers_com_problema)}/{total_fontes} fonte(s) com problema"
    else:
        status = "todas as fontes ok"

    enviar_mensagem(
        f"💓 <b>JobRadar {perfil.nome} ativo</b>\n\n"
        f"Confirmação diária: o ciclo rodou agora ({hora_brasilia}, {status}). "
        f"{total_novas} vaga(s) nova(s) neste ciclo.\n\n"
        "Se essa mensagem parar de chegar, o workflow parou de rodar — "
        "não que faltou vaga."
    )
    definir_metadado(chave, hoje)


def _enviar_digest_diario(perfil: Perfil):
    """No máximo 1 digest por dia (por perfil) — ver item 08. Junta tudo
    que ficou digest_pendente=1 desde o último envio (pode ser de vários
    ciclos de 3h) e manda ranqueado, melhor primeiro.

    Disparo: no ciclo cujo horário UTC bate com DIGEST_HORA_UTC (0 =
    meia-noite UTC = 21h em Brasília) — o cron já passa por essa hora
    exata todo dia, não precisa de agendamento à parte. Mesma lógica de
    "só uma vez por dia" do heartbeat (data salva em metadados), mas com
    um reforço: se por qualquer motivo o ciclo exato de DIGEST_HORA_UTC
    falhar/pular um dia inteiro, manda no primeiro ciclo depois de 24h
    sem envio — não deixa a fila crescer indefinidamente esperando um
    horário exato que pode não voltar a bater certo (ex: workflow atrasado
    pelo GitHub Actions naquele dia).
    """
    if MODO_LISTA_DO_DIA:
        agora = datetime.now(_FUSO_BRASILIA)
        sessoes = _horarios_de_inscricao(agora)
        _enviar_lista_da_sessao(perfil, agora, sessoes)
        if VITRINE_DIARIA:
            _enviar_vitrine_do_dia(perfil, agora, sessoes)
        return

    chave = f"digest_ultimo_dia_{perfil.chave}"
    hoje = date.today()
    agora = datetime.now(timezone.utc)

    ultimo_envio_str = obter_metadado(chave)
    se_ja_enviou_hoje = ultimo_envio_str == hoje.isoformat()
    if se_ja_enviou_hoje:
        return

    # ">=" e não "==": o GitHub Actions atrasa a execução agendada com
    # frequência (medido: 25 min), e com poucos ciclos por dia — depois que
    # o cron parou de rodar de madrugada — um atraso que atravesse a virada
    # da hora faria o digest do dia inteiro ser pulado. Com ">=", o
    # primeiro ciclo a partir da hora-alvo envia; os ciclos seguintes do
    # mesmo dia não repetem, porque a data já ficou salva em metadados.
    horario_certo = agora.hour >= DIGEST_HORA_UTC
    atrasado = ultimo_envio_str is not None and (
        hoje - date.fromisoformat(ultimo_envio_str)
    ).days >= 2
    if not (horario_certo or atrasado):
        return

    vagas_pendentes = obter_vagas_pendentes_digest(perfil.chave)
    if not vagas_pendentes:
        # Marca mesmo sem vaga nenhuma — senão o "atrasado" acima dispara
        # todo ciclo seguinte até aparecer alguma vaga pendente de novo.
        definir_metadado(chave, hoje.isoformat())
        return

    if enviar_digest(vagas_pendentes, perfil.nome):
        marcar_digest_enviado(perfil.chave)
        definir_metadado(chave, hoje.isoformat())
        logger.info(f"[{perfil.nome}] Digest diário enviado: {len(vagas_pendentes)} vaga(s) na fila.")
    else:
        # Não marca metadado nem limpa a fila — tenta de novo no próximo
        # ciclo (ver enviar_digest/marcar_digest_enviado: preferir duplicar
        # a perder vaga).
        logger.warning(
            f"[{perfil.nome}] Falha ao enviar digest diário ({len(vagas_pendentes)} vaga(s) "
            "pendentes) - tenta de novo no próximo ciclo."
        )


def _com_perfil(perfil: Perfil, titulo: str) -> str:
    """Com dois perfis ligados saem duas listas (e duas vitrines) no mesmo
    horário; o nome do perfil no título separa uma da outra. O Brasil fica
    sem nada, como sempre foi."""
    return titulo if perfil.chave == "brasil" else f"🌎 {perfil.nome} · {titulo}"


def _horarios_de_inscricao(agora: datetime) -> list[datetime]:
    """Horários de inscrição da agenda (ontem até depois de amanhã, ver
    _sessoesDeInscricao no Apps Script) ou, se a agenda não responder, os
    de SESSOES_PADRAO da próxima semana."""
    sessoes = sessoes_de_inscricao()
    if sessoes is None:
        sessoes = sessoes_padrao(agora.date(), SESSOES_PADRAO, dias=8)
    return sessoes


def _enviar_lista_da_sessao(perfil: Perfil, agora: datetime | None = None,
                            sessoes: list[datetime] | None = None):
    """Lista de vagas antes de cada horário de inscrição da agenda (ver
    utils/sessoes.py e SESSOES_PADRAO em config.py). Uma lista por horário:
    o início do último horário atendido fica em metadados.

    Junta tudo que ficou na fila desde a lista anterior (2 a 5 dias de
    ciclos) e manda as melhores, na ordem em que vale se inscrever. As que
    não couberem ficam só na planilha, como na lista diária."""
    agora = agora or datetime.now(_FUSO_BRASILIA)
    if sessoes is None:
        sessoes = _horarios_de_inscricao(agora)
    inicio = sessao_da_vez(sessoes, agora, timedelta(hours=ANTECEDENCIA_LISTA_HORAS))
    if inicio is None:
        return

    chave = f"lista_sessao_{perfil.chave}"
    # Em UTC: o mesmo horário vindo da agenda (UTC) ou do padrão (Brasília)
    # tem que dar a mesma marca, senão um ciclo sem agenda repete a lista.
    marca = inicio.astimezone(timezone.utc).isoformat()
    if obter_metadado(chave) == marca:
        return

    vagas_pendentes = obter_lista_do_dia(perfil.chave)
    inicio_local = inicio.astimezone(_FUSO_BRASILIA)
    titulo = _com_perfil(perfil, f"Inscrições de hoje — {inicio_local:%H}h{inicio_local:%M}")
    if not enviar_lista_do_dia(
        vagas_pendentes, titulo, TAMANHO_LISTA_DO_DIA, DIAS_PRAZO_URGENTE,
        bonus_por_fonte=BONUS_LISTA_POR_FONTE, meta=META_INSCRICOES_POR_SESSAO,
    ):
        # Não marca nem limpa a fila: tenta de novo no próximo ciclo (mesma
        # regra do digest — preferir duplicar a perder vaga).
        logger.warning(
            f"[{perfil.nome}] Falha ao enviar a lista da sessão ({len(vagas_pendentes)} vaga(s)) "
            "- tenta de novo no próximo ciclo."
        )
        return

    marcar_digest_enviado(perfil.chave)
    definir_metadado(chave, marca)
    logger.info(f"[{perfil.nome}] Lista da sessão enviada: {len(vagas_pendentes)} vaga(s) na fila.")
    # Planilha enxuta: vaga velha ou já decidida vai pra aba Arquivo, duas
    # vezes por semana, junto com a lista. Best-effort.
    arquivar_antigas()


_FORMATO_ENCONTRADA_EM = "%Y-%m-%d %H:%M:%S"  # CURRENT_TIMESTAMP do SQLite, em UTC


def _enviar_vitrine_do_dia(perfil: Perfil, agora: datetime, sessoes: list[datetime]):
    """Uma vez por dia, nos dias SEM horário de inscrição: as vagas novas
    desde a vitrine anterior, num formato pra olhar rápido (ver
    VITRINE_DIARIA em config.py). Não mexe na fila — quem limpa a fila é a
    lista do horário de inscrição.

    A marca em metadados é o instante do último envio, em UTC e no formato
    de encontrada_em: serve tanto pra "já mandei hoje" quanto pra "vagas
    depois de quando". Em dia de inscrição a marca não anda, então a
    vitrine seguinte pega o que sobrou na fila depois da lista."""
    chave = f"vitrine_ultima_{perfil.chave}"
    ultima = obter_metadado(chave)
    hoje = agora.astimezone(_FUSO_BRASILIA).date()
    if ultima:
        ultima_local = datetime.strptime(ultima, _FORMATO_ENCONTRADA_EM).replace(
            tzinfo=timezone.utc).astimezone(_FUSO_BRASILIA)
        if ultima_local.date() == hoje:
            return
    if agora.astimezone(_FUSO_BRASILIA).hour < VITRINE_HORA_LOCAL:
        return
    if tem_sessao_no_dia(sessoes, hoje):
        return

    agora_utc = agora.astimezone(timezone.utc)
    desde = ultima or (agora_utc - timedelta(days=1)).strftime(_FORMATO_ENCONTRADA_EM)
    vagas = obter_vitrine(perfil.chave, desde)
    if vagas:
        proxima = proxima_sessao(sessoes, agora)
        titulo = _com_perfil(perfil, f"Vitrine de {DIAS_DA_SEMANA[hoje.weekday()]}, {hoje:%d/%m}")
        if not enviar_vitrine(
            vagas, titulo, VITRINE_DESTAQUES, VITRINE_MAX_LINHAS,
            proxima=descrever_sessao(proxima, hoje) if proxima else None, hoje=hoje,
        ):
            logger.warning(f"[{perfil.nome}] Falha ao enviar a vitrine - tenta de novo no próximo ciclo.")
            return
        logger.info(f"[{perfil.nome}] Vitrine enviada: {len(vagas)} vaga(s) nova(s).")
    definir_metadado(chave, agora_utc.strftime(_FORMATO_ENCONTRADA_EM))


def ciclo_de_busca(perfil: Perfil):
    total_novas = 0
    total_brutas = 0
    total_filtradas = 0
    scrapers_com_problema = []
    descartes_escopo_ciclo: Counter = Counter()

    termos_do_ciclo = _proximo_bloco_termos(perfil)
    logger.info(
        f"[{perfil.nome}] Bloco de termos deste ciclo: {len(termos_do_ciclo)}/"
        f"{len(perfil.termos_busca)} — {', '.join(termos_do_ciclo)}"
    )
    scrapers = _construir_scrapers(perfil, termos_do_ciclo)

    # A parte lenta (abrir navegador, navegar, esperar seletor) roda em
    # paralelo aqui. Tudo que segue (filtrar, checar dedup, notificar,
    # salvar) continua rodando só na thread principal, um scraper de cada
    # vez, conforme a future dele termina — nunca duas threads escrevendo
    # no SQLite ou chamando o Telegram ao mesmo tempo. Cada scraper já é
    # auto-contido (cria e fecha seu(s) próprio(s) browser(s) Playwright
    # dentro de buscar_vagas()), então dá pra rodar vários ao mesmo tempo em
    # threads sem risco — nenhum compartilha Browser/Page com outro.
    with ThreadPoolExecutor(max_workers=perfil.max_scrapers_concorrentes) as executor:
        futures = {executor.submit(scraper.buscar_vagas): scraper for scraper in scrapers}

        for future in as_completed(futures):
            scraper = futures[future]
            nome = scraper.__class__.__name__

            try:
                vagas = future.result()
            except Exception as e:
                logger.error(f"[{perfil.nome}] Erro no scraper {nome}: {e}")
                scrapers_com_problema.append(nome)
                continue

            # Cada scraper trata timeout por termo internamente (só loga e
            # segue pro próximo termo), então um site totalmente bloqueado
            # não lança exceção pra cá — só devolve lista vazia. Por isso
            # também contamos "0 vaga bruta nessa fonte" como problema, não
            # só exceção.
            if not vagas:
                logger.warning(f"[{perfil.nome}] {nome} não retornou nenhuma vaga bruta neste ciclo.")
                scrapers_com_problema.append(nome)
                continue

            total_brutas += len(vagas)
            vagas_filtradas, descartes = filtrar_vagas(vagas, perfil.regras, enriquecer=_enriquecer_vaga)
            descartes_escopo_ciclo.update(descartes)

            # Eixo secundário (Ibéria, quando ligado): mesma regra de cargo,
            # cidade diferente — sem duplicar o que já bateu na regra
            # primária.
            vagas_secundarias = []
            if perfil.eixo_secundario_ativo and perfil.regras_eixo_secundario is not None:
                ids_filtradas = {v.id for v in vagas_filtradas}
                candidatas, descartes_secundario = filtrar_vagas(vagas, perfil.regras_eixo_secundario, enriquecer=_enriquecer_vaga)
                descartes_escopo_ciclo.update(descartes_secundario)
                vagas_secundarias = [v for v in candidatas if v.id not in ids_filtradas]

            total_filtradas += len(vagas_filtradas) + len(vagas_secundarias)

            novas_da_fonte = 0
            for vaga in vagas_filtradas:
                # Vaga em português no perfil internacional (empresa
                # brasileira na busca da América Latina): fica de fora SEM
                # salvar, porque ja_vista vale pros dois perfis e salvar
                # aqui esconderia a vaga do perfil Brasil.
                if perfil.somente_ingles and anuncio_em_portugues(vaga.titulo, vaga.descricao):
                    logger.info(f"[{perfil.nome}] Anúncio em português, fica pro perfil Brasil: {vaga.titulo} - {vaga.empresa}")
                    continue

                if ja_vista(vaga):
                    continue

                # Corte da NOTA_MINIMA: o que fica abaixo não vai pra lista.
                if _abaixo_da_nota_minima(vaga, perfil):
                    continue

                # Item 08: só notifica na hora quando a nota passa do
                # limiar (ver LIMIAR_DIGEST_IMEDIATO em config.py) — abaixo
                # disso, vai pra fila do digest diário sem mensagem
                # individual (ver _enviar_digest_diario). Fila é salvar com
                # digest_pendente=True: não tem "notificação que pode
                # falhar" nesse caminho (a mensagem só sai no digest, depois),
                # então salvar direto não arrisca perder a vaga do jeito que
                # salvar ANTES de notificar arriscava no caminho imediato.
                imediata = _e_imediata(vaga)
                if imediata:
                    # Notifica ANTES de salvar. Se salvasse primeiro e o
                    # Telegram falhasse, a vaga ficava marcada como "vista"
                    # pra sempre — o próximo ciclo pulava ela em ja_vista()
                    # e a vaga se perdia sem nunca ter sido notificada de
                    # verdade.
                    if not notificar_vaga(vaga):
                        logger.warning(
                            f"[{perfil.nome}] Falha ao notificar '{vaga.titulo}' - não marcada "
                            "como vista, tenta de novo no próximo ciclo."
                        )
                        continue
                    salvar_vaga(vaga, perfil_chave=perfil.chave)
                    logger.info(f"[{perfil.nome}] Nova vaga: {vaga.titulo} - {vaga.empresa}")
                else:
                    salvar_vaga(vaga, perfil_chave=perfil.chave, digest_pendente=True)
                    motivo_digest = "vaga antiga" if vaga.publicacao_antiga else f"relevância {vaga.relevancia}/10"
                    logger.info(
                        f"[{perfil.nome}] Nova vaga (digest, {motivo_digest}): "
                        f"{vaga.titulo} - {vaga.empresa}"
                    )

                # DEPOIS de salvar, nunca antes: a planilha é canal extra
                # (ver exporters/sheets.py) e não pode virar pré-requisito
                # de nada. Falha aqui só loga — a vaga já está notificada e
                # marcada como vista, e repetir o ciclo por causa da
                # planilha é o que faria a vaga ser notificada duas vezes.
                exportar_vaga(
                    vaga,
                    perfil_nome=perfil.nome,
                    canal="imediata" if imediata else ("lista do dia" if MODO_LISTA_DO_DIA else "digest"),
                    motivo=vaga.motivo_aprovacao(perfil.regras),
                    descricao=vaga.descricao,
                )

                total_novas += 1
                novas_da_fonte += 1

            for vaga in vagas_secundarias:
                if ja_vista(vaga):
                    continue

                # Mesmas regras do loop acima (nota mínima, imediata).
                if _abaixo_da_nota_minima(vaga, perfil, exploratoria=True):
                    continue
                imediata = _e_imediata(vaga)
                if imediata:
                    if not notificar_vaga_exploratoria(vaga):
                        logger.warning(
                            f"[{perfil.nome}] Falha ao notificar '{vaga.titulo}' (exploratória) - "
                            "não marcada como vista, tenta de novo no próximo ciclo."
                        )
                        continue
                    salvar_vaga(vaga, perfil_chave=perfil.chave)
                    logger.info(
                        f"[{perfil.nome}] Nova vaga exploratória ({perfil.eixo_secundario_rotulo}): "
                        f"{vaga.titulo} - {vaga.empresa}"
                    )
                else:
                    salvar_vaga(vaga, perfil_chave=perfil.chave, digest_pendente=True, exploratoria=True)
                    motivo_digest = "vaga antiga" if vaga.publicacao_antiga else f"relevância {vaga.relevancia}/10"
                    logger.info(
                        f"[{perfil.nome}] Nova vaga exploratória (digest, {motivo_digest}): "
                        f"{vaga.titulo} - {vaga.empresa}"
                    )

                # Regras do eixo secundário, não as primárias: é por elas
                # que a vaga exploratória passou (ver regras_eixo_secundario
                # em perfis.py), então é o motivo delas que explica a linha.
                exportar_vaga(
                    vaga,
                    perfil_nome=perfil.nome,
                    canal="imediata" if imediata else ("lista do dia" if MODO_LISTA_DO_DIA else "digest"),
                    motivo=vaga.motivo_aprovacao(perfil.regras_eixo_secundario),
                    exploratoria=True,
                    descricao=vaga.descricao,
                )

                total_novas += 1
                novas_da_fonte += 1

            # Funil por fonte: sem isso só dava pra ver bruta (por fonte) e
            # nova (só o total do ciclo) — o meio (quanto o filtro de
            # cargo/cidade descarta, fonte por fonte) ficava invisível.
            logger.info(
                f"[{perfil.nome}][{nome}] Funil: {len(vagas)} brutas → "
                f"{len(vagas_filtradas) + len(vagas_secundarias)} filtradas → {novas_da_fonte} novas"
            )
            # MEDIDO (dez/2026): o LinkedIn passou de 17/08 a 02/12 trazendo
            # ~480 vagas por ciclo e aprovando zero, e o funil acima não
            # mostrava o porquê — a busca por location=Brasil tinha passado
            # a devolver vaga dos EUA. Fonte com volume e zero aprovação é
            # sinal de quebra, não de falta de vaga: mostra uma amostra.
            if len(vagas) >= _MIN_BRUTAS_DIAGNOSTICO and not (vagas_filtradas or vagas_secundarias):
                amostra = "; ".join(f"{v.titulo} ({v.local})" for v in vagas[:5])
                logger.warning(
                    f"[{perfil.nome}][{nome}] {len(vagas)} brutas e nenhuma aprovada — "
                    f"amostra: {amostra}"
                )

    logger.info(
        f"[{perfil.nome}] Ciclo concluído: {total_brutas} brutas → {total_filtradas} filtradas → "
        f"{total_novas} nova(s)."
    )

    # MEDIDO: descarte por escopo era invisível no log — o funil mostra
    # bruta → filtrada → nova, mas nunca QUAL escopo derrubou vaga nem
    # QUANTAS. Um escopo mal reconhecido (texto cru tipo "lagos nigeria",
    # não mapeado em _MERCADOS_REMOTO) barra do jeito certo, mas some sem
    # rastro — foi assim que um bug real (escopo virando allowlist) passou
    # despercebido até virar relato explícito. Loga só quando há descarte
    # (a maioria dos ciclos não tem nenhum), ordenado do que mais derrubou
    # vaga pro que menos derrubou.
    if descartes_escopo_ciclo:
        detalhe = "; ".join(
            f"{escopo} ({n})" for escopo, n in descartes_escopo_ciclo.most_common()
        )
        logger.info(f"[{perfil.nome}] Descarte por escopo: {detalhe}")

    # Alerta de saúde: se a maioria das fontes falhou/voltou vazia, avisa no
    # Telegram. Sem isso, um bloqueio geral ou mudança de layout passaria
    # despercebido — o workflow do GitHub Actions continuaria "verde" mesmo
    # com tudo quebrado.
    if scrapers and len(scrapers_com_problema) >= len(scrapers) / 2:
        enviar_mensagem(
            f"⚠️ <b>JobRadar {perfil.nome} com problema</b>\n\n"
            f"{len(scrapers_com_problema)}/{len(scrapers)} fontes falharam ou voltaram "
            f"vazias neste ciclo: {', '.join(scrapers_com_problema)}.\n\n"
            "Vale checar o log do GitHub Actions."
        )

    _enviar_heartbeat_diario(perfil, total_novas, scrapers_com_problema, len(scrapers))
    _enviar_digest_diario(perfil)


def _rodar_um_ciclo_de_cada(perfis: list[Perfil], ignorar_cadencia: bool = False):
    # Uma vez por execução, não por perfil: o offset do getUpdates (ver
    # processar_feedback_pendente) é global — feedback de vaga não tem
    # perfil, e rodar duas vezes na mesma execução só gastaria uma chamada
    # de API à toa (a segunda sempre veria "nada novo desde a última vez").
    processar_feedback_pendente(ao_registrar_acao=_registrar_acao_na_planilha)

    for perfil in perfis:
        if perfil.uma_vez_por_dia and not ignorar_cadencia and _perfil_ja_rodou_hoje(perfil):
            logger.info(
                f"[{perfil.nome}] Já rodou hoje (perfil de cadência diária) — pulando neste ciclo."
            )
            # A busca pula, a entrega não (dez/2026): o perfil internacional
            # busca no primeiro ciclo do dia, mas a lista do horário de
            # inscrição sai no ciclo das 17h e a vitrine depois das 19h.
            _enviar_digest_diario(perfil)
            continue

        print(f"\n{'=' * 50}")
        print(f"PERFIL: {perfil.nome.upper()}")
        print("=" * 50)

        print("\nPalavras monitoradas:")
        for palavra in perfil.palavras_monitoradas:
            print(f"• {palavra}")

        if perfil.paises_pesquisados:
            print("\nPaíses pesquisados:")
            for pais in perfil.paises_pesquisados:
                print(f"• {pais}")

        ciclo_de_busca(perfil)

        # Marca DEPOIS de rodar: se o ciclo morrer no meio (fonte travada,
        # timeout do runner), o perfil não fica marcado como "já rodou hoje"
        # e tenta de novo no ciclo seguinte, em vez de sumir pelo resto do
        # dia. É o oposto da escolha feita em _construir_scrapers, onde
        # marcar antes é o certo — lá o risco é uma fonte lenta ser
        # retentada a cada ciclo; aqui, é o perfil inteiro não rodar.
        if perfil.uma_vez_por_dia:
            definir_metadado(f"perfil_ultimo_dia_{perfil.chave}", _data_local().isoformat())


def main():
    parser = argparse.ArgumentParser(description="JobRadar - monitor de vagas")
    parser.add_argument(
        "--perfil",
        required=True,
        nargs="+",
        choices=sorted(PERFIS.keys()),
        help=(
            "Qual(is) mercado(s) rodar nesta execução — 'brasil', 'internacional', "
            "ou os dois (--perfil brasil internacional)."
        ),
    )
    parser.add_argument(
        "--ignorar-cadencia-diaria",
        action="store_true",
        help="Roda também os perfis marcados com uma_vez_por_dia mesmo que já tenham "
             "rodado hoje (ver perfis.py). Usado no disparo MANUAL do workflow: quem "
             "aperta o botão está pedindo aquele perfil agora, e a cadência existe pra "
             "controlar o automático, não pra impedir o pedido explícito.",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Roda um único ciclo de busca (de cada perfil selecionado) e encerra "
             "(usado no GitHub Actions, que já dispara o script periodicamente via cron).",
    )
    args = parser.parse_args()

    perfis_selecionados = [PERFIS[chave] for chave in args.perfil]

    if not args.once:
        print(f"\nIntervalo de checagem: {INTERVALO_MINUTOS} min\n")

    # Chamado UMA VEZ só, antes de qualquer perfil rodar — não por perfil.
    # A checagem de "banco suspeito" (ver database.py) compara se o arquivo
    # já existia ANTES desta execução; se cada perfil chamasse iniciar_db()
    # separadamente na mesma execução, o segundo perfil veria o arquivo que
    # o primeiro acabou de criar/popular momentos atrás e podia disparar
    # falso positivo (arquivo "já existia" só porque o perfil anterior já
    # rodou nesta mesma execução, não porque é run antigo de verdade).
    try:
        iniciar_db()
    except BancoVazioSuspeito as e:
        logger.error(str(e))
        nomes = ", ".join(p.nome for p in perfis_selecionados)
        enviar_mensagem(f"🛑 <b>JobRadar abortado</b>\n\nPerfis desta execução: {nomes}\n\n{e}")
        sys.exit(1)

    if args.once:
        _rodar_um_ciclo_de_cada(perfis_selecionados, args.ignorar_cadencia_diaria)
        return

    while True:
        _rodar_um_ciclo_de_cada(perfis_selecionados, args.ignorar_cadencia_diaria)
        logger.info(f"Aguardando {INTERVALO_MINUTOS} minutos até a próxima checagem...")
        time.sleep(INTERVALO_MINUTOS * 60)


if __name__ == "__main__":
    main()
