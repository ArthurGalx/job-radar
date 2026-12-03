"""Descrição de uma vaga do LinkedIn.

A busca pública só traz o card (título, empresa, local). O texto do anúncio
vem de outro endpoint público, por id da vaga:
/jobs-guest/jobs/api/jobPosting/{id} — um GET simples, sem navegador, com
o corpo dentro de `show-more-less-html__markup`.

MEDIDO ao vivo (dez/2026): em 4 vagas seguidas, 2 voltaram 200 com o
texto e 2 voltaram 429 (limite de requisições). Tentar de novo depois de
alguns segundos resolve, então há retry com espera crescente. Sem
descrição a vaga não é descartada: afinidade e encaixe só ficam neutros.

Sem descrição, toda vaga de PO do LinkedIn pontuava igual — e o LinkedIn
é a maior fonte do radar (ver _GEO_IDS em scrapers/linkedin.py).
"""

import re
import time

import requests

from logger import get_logger
from scrapers.descricao_comum import MAX_CARACTERES, limpar_html

logger = get_logger()

_URL = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{id}"
_CABECALHOS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}
_TIMEOUT = 20
_ESPERAS_429 = (3, 8)  # segundos antes da 2ª e da 3ª tentativa

_PADRAO_ID = re.compile(r"(\d{6,})/?$")
_PADRAO_CORPO = re.compile(
    r'class="show-more-less-html__markup[^"]*"[^>]*>(.*?)</div>', re.DOTALL
)


def extrair_id(link: str) -> str:
    """".../jobs/view/product-owner-at-b3-4496035778" -> "4496035778"."""
    m = _PADRAO_ID.search(link.split("?")[0])
    return m.group(1) if m else ""


def extrair_texto(pagina: str) -> str:
    """Corpo do anúncio a partir do HTML do endpoint. Função pura — é a
    parte que os testes cobrem."""
    m = _PADRAO_CORPO.search(pagina)
    if not m:
        return ""
    return limpar_html(m.group(1))[:MAX_CARACTERES]


def buscar_descricao(link: str) -> str:
    """Texto do anúncio, ou "" em qualquer falha."""
    id_vaga = extrair_id(link)
    if not id_vaga:
        return ""

    for tentativa in range(len(_ESPERAS_429) + 1):
        try:
            resposta = requests.get(
                _URL.format(id=id_vaga), headers=_CABECALHOS, timeout=_TIMEOUT
            )
        except requests.RequestException as e:
            logger.warning(f"[LinkedIn] descrição {id_vaga}: {type(e).__name__}")
            return ""

        if resposta.status_code == 429 and tentativa < len(_ESPERAS_429):
            time.sleep(_ESPERAS_429[tentativa])
            continue
        if resposta.status_code != 200:
            logger.warning(f"[LinkedIn] descrição {id_vaga}: HTTP {resposta.status_code}")
            return ""
        return extrair_texto(resposta.text)
    return ""
