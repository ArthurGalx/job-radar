"""Vagas dos alertas que chegam no Gmail (LinkedIn e Glassdoor).

Fonte diferente das outras: não busca nada na internet. Os sites mandam
alertas por e-mail todo dia, e o Apps Script da planilha (que já roda na
conta Google do usuário) lê esses e-mails e devolve o corpo pra cá — ação
"emails" em docs/planilha_apps_script.gs. Sem senha de app, sem IMAP e sem
token novo: usa o mesmo SHEETS_WEBHOOK_URL/SHEETS_TOKEN do export.

MEDIDO (dez/2026, 30 dias da caixa):
- 86 alertas do LinkedIn, com 6 a 26 vagas cada. De 11 vagas de dois
  alertas recentes, 10 NÃO estavam no banco — o alerta é montado pelo
  perfil do usuário, a busca pública do radar não chega nelas;
- 29 alertas do Glassdoor, fonte que o radar não tinha.
Outros remetentes ficaram de fora: Google Vagas (só "trainee", quase tudo
fora da área e sem link direto), beBee ("combina 5% com você"), Catho e
Cia de Estágios.

O repositório é PÚBLICO e o jobs.db vai commitado: os links dos e-mails
carregam token de rastreio ligado à conta (otpToken, midToken, uido) e
NUNCA são salvos. Só o id da vaga é aproveitado, pra montar o link limpo.
Pelo mesmo motivo, nada do corpo do e-mail vai pro log.
"""

import html
import re

import requests

from config import SHEETS_TOKEN, SHEETS_WEBHOOK_URL
from job import Job, _normalizar
from logger import get_logger
from scrapers.base import BaseScraper

logger = get_logger()

_TIMEOUT = 90  # o Apps Script lê o Gmail antes de responder

# ---------------------------------------------------------------------------
# LinkedIn — texto puro, um bloco por vaga:
#
#   Product Owner - Programa de Pontos
#   BTG Pactual
#   São Paulo, SP
#
#   1 conexão
#   Visualizar vaga: https://www.linkedin.com/comm/jobs/view/4473586338/?...
# ---------------------------------------------------------------------------

_PADRAO_VAGA_LINKEDIN = re.compile(
    r"(?:Visualizar vaga|View job):\s*https://www\.linkedin\.com/(?:comm/)?jobs/view/(\d+)"
)

# Linhas de "prova social" entre o card e o link. Casadas na linha inteira
# (normalizada) pra não engolir título que só contenha a palavra.
_RUIDO_LINKEDIN = (
    re.compile(r"^\d+ conex(ao|oes)$"),
    re.compile(r"^\d+ ex-(alunos?|funcionari[oa]s?)\b"),
    re.compile(r"^esta empresa esta contratando$"),
    re.compile(r"^candidate-se com curriculo e perfil$"),
    re.compile(r"^candidatura simplificada$"),
    re.compile(r"^recrutando (agora|ja)$"),
    re.compile(r"^-{3,}$"),
)


def _e_ruido(linha: str) -> bool:
    normalizada = _normalizar(linha)
    return any(p.search(normalizada) for p in _RUIDO_LINKEDIN)


def _modalidade(local: str) -> str:
    # Mesma regra do scraper do LinkedIn: só marca o que o card diz.
    return "Remoto" if re.search(r"\bremot[oa]\b|\bremote\b", _normalizar(local)) else ""


def vagas_do_linkedin(texto: str) -> list[Job]:
    """Vagas de um alerta do LinkedIn (corpo em texto puro). Função pura."""
    vagas = []
    inicio = 0
    for m in _PADRAO_VAGA_LINKEDIN.finditer(texto or ""):
        trecho = texto[inicio:m.start()]
        inicio = m.end()
        linhas = [l.strip() for l in trecho.splitlines()]
        card = [l for l in linhas if l and not _e_ruido(l)][-3:]
        if len(card) < 3:
            continue
        titulo, empresa, local = card
        vagas.append(Job(
            titulo=titulo,
            empresa=empresa,
            local=local,
            link=f"https://www.linkedin.com/jobs/view/{m.group(1)}",
            site="LinkedIn",
            modalidade=_modalidade(local),
            publicado_em="",
        ))
    return vagas


# ---------------------------------------------------------------------------
# Glassdoor — HTML, um <a> por vaga apontando pra partner/jobListing.htm com
# jobListingId; dentro dele, nessa ordem: empresa, nota (opcional), título,
# local, "Candidatura rápida" (opcional) e idade ("6 dia(s)").
# ---------------------------------------------------------------------------

_PADRAO_CARD_GLASSDOOR = re.compile(
    r'<a href="(https://www\.glassdoor\.com[^"]*/partner/jobListing\.htm\?[^"]*)"[^>]*>(.*?)</a>',
    re.DOTALL,
)
_PADRAO_ID_GLASSDOOR = re.compile(r"[?&]jobListingId=(\d+)")
_PADRAO_TAG = re.compile(r"<[^>]+>")
_PADRAO_NOTA = re.compile(r"^\d[.,]\d\s*★$")
_PADRAO_IDADE = re.compile(r"^(\d+)\s*dia\(s\)$")
_SEGMENTOS_IGNORADOS = {"candidatura rapida"}


def _idade_glassdoor(segmento: str) -> str:
    m = _PADRAO_IDADE.match(segmento)
    if m:
        dias = int(m.group(1))
        return "há 1 dia" if dias == 1 else f"há {dias} dias"
    if re.match(r"^\d+\s*h$", segmento):
        return "hoje"
    return ""


def vagas_do_glassdoor(corpo_html: str) -> list[Job]:
    """Vagas de um alerta do Glassdoor (corpo HTML). Função pura."""
    vagas = []
    for href, interno in _PADRAO_CARD_GLASSDOOR.findall(corpo_html or ""):
        m = _PADRAO_ID_GLASSDOOR.search(html.unescape(href))
        if not m:
            continue
        segmentos = [
            html.unescape(s).strip()
            for s in _PADRAO_TAG.split(interno)
        ]
        segmentos = [
            s for s in segmentos
            if s and not _PADRAO_NOTA.match(s) and _normalizar(s) not in _SEGMENTOS_IGNORADOS
        ]
        publicado_em = ""
        if segmentos and _idade_glassdoor(segmentos[-1]):
            publicado_em = _idade_glassdoor(segmentos.pop())
        if len(segmentos) < 3:
            continue
        empresa, titulo, local = segmentos[0], segmentos[1], segmentos[2]
        vagas.append(Job(
            titulo=titulo,
            empresa=empresa,
            local=local,
            link=f"https://www.glassdoor.com.br/job-listing/j?jl={m.group(1)}",
            site="Glassdoor",
            modalidade=_modalidade(local),
            publicado_em=publicado_em,
        ))
    return vagas


_LEITORES = {
    "jobalerts-noreply@linkedin.com": vagas_do_linkedin,
    "noreply@glassdoor.com": vagas_do_glassdoor,
}


def vagas_dos_emails(emails: list[dict]) -> list[Job]:
    """Junta as vagas de todos os e-mails devolvidos pelo Apps Script,
    sem repetir link (o mesmo alerta chega em mais de um ciclo e a mesma
    vaga aparece em dois alertas). Função pura."""
    vistas = set()
    vagas = []
    for email in emails or []:
        leitor = _LEITORES.get((email.get("remetente") or "").lower())
        if leitor is None:
            continue
        for vaga in leitor(email.get("corpo") or ""):
            if vaga.link not in vistas:
                vistas.add(vaga.link)
                vagas.append(vaga)
    return vagas


class EmailAlertasScraper(BaseScraper):

    def __init__(self, termos_busca: list[str]):
        # Os alertas já vêm filtrados pelo que o usuário configurou em cada
        # site; quem decide o que entra é o filtro de cargo do projeto.
        self.termos_busca = termos_busca

    def buscar_vagas(self) -> list[Job]:
        if not SHEETS_WEBHOOK_URL or not SHEETS_TOKEN:
            logger.info("[E-mail] Sem SHEETS_WEBHOOK_URL/SHEETS_TOKEN — fonte desligada.")
            return []

        try:
            resposta = requests.post(
                SHEETS_WEBHOOK_URL,
                json={"token": SHEETS_TOKEN, "acao": "emails"},
                timeout=_TIMEOUT,
            )
            resposta.raise_for_status()
            corpo = resposta.json()
        except requests.RequestException as e:
            # Nunca logar a URL: ela é o próprio segredo (ver exporters/sheets.py).
            logger.warning(f"[E-mail] {type(e).__name__} ao chamar o Apps Script")
            return []
        except ValueError:
            logger.warning("[E-mail] Apps Script respondeu fora do formato JSON.")
            return []

        if not corpo.get("ok"):
            logger.warning(
                f"[E-mail] Apps Script recusou: {str(corpo.get('erro', ''))[:120]} "
                "(a versão publicada tem a ação 'emails'?)"
            )
            return []

        emails = corpo.get("emails") or []
        vagas = vagas_dos_emails(emails)
        logger.info(f"[E-mail] {len(emails)} alerta(s) lido(s), {len(vagas)} vaga(s)")
        return vagas
