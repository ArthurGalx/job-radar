"""Job.id: hash do link sem a query de rastreio, mas com o parâmetro que
identifica a vaga quando a fonte só tem ele (dez/2026 — ver Job.id)."""

import pytest

from job import Job


def _job(link):
    return Job(titulo="PO", empresa="Empresa", local="São Paulo - SP", link=link,
               site="Teste", modalidade="Remoto", publicado_em="hoje")


@pytest.mark.parametrize(
    "link_a,link_b",
    [
        ("https://br.indeed.com/viewjob?jk=af66306fca87168f", "https://br.indeed.com/viewjob?jk=360a20e511c19de3"),
        ("https://carreiras.btgpactual.com/vagas?gh_jid=6277313004", "https://carreiras.btgpactual.com/vagas?gh_jid=6277313999"),
        ("https://www.glassdoor.com.br/job-listing/j?jl=1010342921089", "https://www.glassdoor.com.br/job-listing/j?jl=1010338294409"),
    ],
    ids=["indeed", "greenhouse-carreira-propria", "glassdoor"],
)
def test_vagas_diferentes_no_mesmo_endereco_tem_ids_diferentes(link_a, link_b):
    assert _job(link_a).id != _job(link_b).id


def test_rastreio_na_query_continua_ignorado():
    base = "https://motiva.gupy.io/job/eyJqb2JJZCI6MTMwMDQ1ODV9"
    assert _job(base + "?jobBoardSource=gupy_portal").id == _job(base).id
    assert _job("https://br.indeed.com/viewjob?jk=abc&from=serp").id == _job("https://br.indeed.com/viewjob?jk=abc").id


def test_link_sem_parametro_identificador_mantem_id_antigo():
    # Mesmo hash de antes da mudança: md5 do link sem query.
    import hashlib
    link = "https://br.linkedin.com/jobs/view/product-owner-at-b3-4496035778?trk=abc"
    assert _job(link).id == hashlib.md5(b"https://br.linkedin.com/jobs/view/product-owner-at-b3-4496035778").hexdigest()
