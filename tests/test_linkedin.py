"""Parâmetro de location do scraper do LinkedIn (scrapers/linkedin.py)."""

from scrapers.linkedin import parametro_location


def test_brasil_vai_com_geo_id():
    """MEDIDO (dez/2026): só com location=Brasil a busca pública devolvia
    vaga dos EUA, e o filtro de cidade aprovava zero de ~480 por ciclo."""
    assert parametro_location("Brasil") == "location=Brasil&geoId=106057199"
    assert parametro_location("Brazil") == "location=Brazil&geoId=106057199"


def test_location_sem_geo_id_conhecido_vai_so_por_texto():
    """Portugal funciona por texto (conferido ao vivo); sem geoId inventado."""
    assert parametro_location("Portugal") == "location=Portugal"
    assert parametro_location("São Paulo, Brazil") == "location=S%C3%A3o+Paulo%2C+Brazil"


# ---------------------------------------------------------------------------
# Descrição (scrapers/descricao_linkedin.py)
# ---------------------------------------------------------------------------

from scrapers.descricao_linkedin import extrair_id, extrair_texto


def test_extrai_id_do_link_da_vaga():
    link = "https://br.linkedin.com/jobs/view/8202-product-owner-s%C3%AAnior-tesouro-direto-at-b3-4496035778"
    assert extrair_id(link) == "4496035778"
    assert extrair_id(link + "?trk=abc") == "4496035778"
    assert extrair_id("https://br.linkedin.com/jobs/") == ""


def test_extrai_corpo_do_anuncio():
    pagina = (
        '<section><div class="show-more-less-html__markup relative">'
        "<p>Definir e priorizar o backlog.</p><ul><li>Scrum</li><li>SQL</li></ul>"
        "</div></section>"
    )
    texto = extrair_texto(pagina)
    assert "Definir e priorizar o backlog." in texto
    assert "Scrum" in texto and "SQL" in texto
    assert "<" not in texto


def test_pagina_sem_corpo_devolve_vazio():
    assert extrair_texto("<html>authwall</html>") == ""
