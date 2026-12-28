"""Perfis de mercado (Brasil / Internacional) do JobRadar.

Antes disso existiam DOIS programas quase idênticos — main.py e
main_intl.py — cada um com sua própria cópia do ciclo de busca (buscar →
filtrar → checar dedup → notificar antes de salvar → funil por fonte →
alerta de saúde → heartbeat). O que diverge de verdade entre os dois
mercados é só DADO: fontes, termos de busca, cidades aceitas, regra de
cargo. A lógica de execução em si é a mesma — daí valer a pena descrever
cada mercado como um objeto (`Perfil`) e ter um único motor (main.py) que
roda qualquer um dos dois, escolhido em tempo de execução via `--perfil`.

Cada `Perfil` tem uma `chave` curta (usada tanto no argumento --perfil
quanto como sufixo nas chaves da tabela `metadados` — rodízio de termos,
cadência de baixa frequência e heartbeat ficam isolados por perfil, mesmo
os dois perfis rodando na mesma execução do workflow e escrevendo no mesmo
jobs.db).
"""

from dataclasses import dataclass, field

from config import (
    KEYWORDS,
    KEYWORDS_CARGO_FORTE,
    KEYWORDS_CARGO_AMBIGUO,
    KEYWORDS_CARGO_COM_NIVEL,
    NIVEIS_QUE_CONFIRMAM_CARGO,
    KEYWORDS_CARGO_COM_IA,
    TERMOS_IA_TITULO,
    QUALIFICADORES_DOMINIO,
    FERRAMENTAS_TITULO,
    QUALIFICADORES_CARGO,
    CIDADES,
    CIDADES_EUROPA_IBERICA,
    ATIVAR_EIXO_IBERICO_BR,
    MERCADOS_REMOTO_ACEITOS,
    IDIOMAS_NAO_FALADOS,
    NIVEIS_EXCLUIDOS,
    TERMOS_EXCLUIDOS_TITULO,
    QUALIFICADORES_TRAINEE,
    TERMOS_EXCLUIDOS_TRAINEE,
    EMPRESAS_TRAINEE,
    SETORES_RESTRITOS,
    EMPRESAS_SETOR_RESTRITO,
    EMPRESAS_ATS,
    TERMOS_BUSCA,
    TERMOS_POR_CICLO,
)
from config_intl import (
    KEYWORDS_INTL,
    KEYWORDS_AMBIGUO_INTL,
    QUALIFICADORES_DOMINIO_INTL,
    TERMOS_BUSCA_INTL,
    TERMOS_POR_CICLO_INTL,
    LOCATIONS_INTL,
    CIDADES_INTL,
    ATIVAR_EIXO_IBERICO,
    MERCADOS_REMOTO_ACEITOS_INTL,
    TERMOS_EXCLUIDOS_INTL,
    KEYWORDS_COM_NIVEL_INTL,
    EMPRESAS_ATS_INTL,
)
from job import RegrasFiltro
from scrapers.ats import AtsScraper
from scrapers.geekhunter import GeekHunterScraper
from scrapers.gupy import GupyScraper
from scrapers.indeed import IndeedScraper
from scrapers.jobs99 import Jobs99Scraper
from scrapers.linkedin import LinkedInScraper
from scrapers.linkedin_intl import LinkedInIntlScraper
from scrapers.sejatrainee import SejaTraineeScraper
from scrapers.email_alertas import EmailAlertasScraper
from scrapers.solides import SolidesScraper
from scrapers.weworkremotely_intl import WeWorkRemotelyIntlScraper

# "alta" roda TODO ciclo; "baixa" roda só na primeira execução de cada dia
# (ver _fontes_baixa_frequencia_ja_rodaram_hoje em main.py). Existe pra
# fonte de baixo rendimento não pesar no custo de todo ciclo.
FREQUENCIA_ALTA = "alta"
FREQUENCIA_BAIXA = "baixa"


@dataclass
class DefinicaoScraper:
    """Uma fonte dentro de um perfil.

    `kwargs_extras`: além de `termos_busca` (que todo scraper recebe), fonte
    internacional precisa de argumento próprio — `locations=` no
    LinkedInIntlScraper, `dominios=` no IndeedIntlScraper. Fonte do perfil
    BR não precisa de nada extra (LinkedInScraper já traz seus países
    default de config.py), então fica com kwargs_extras vazio.
    """
    classe: type
    frequencia: str
    kwargs_extras: dict = field(default_factory=dict)


@dataclass
class Perfil:
    chave: str  # "brasil" / "internacional" — valor do --perfil e sufixo de chave em metadados
    nome: str  # nome de exibição nos logs/Telegram, ex: "Internacional"
    palavras_monitoradas: list[str]
    paises_pesquisados: list[str] | None  # só o perfil internacional imprime isso no banner
    regras: RegrasFiltro
    regras_eixo_secundario: RegrasFiltro | None
    eixo_secundario_ativo: bool
    eixo_secundario_rotulo: str  # usado só no texto do log ("Nova vaga exploratória (<rótulo>)")
    termos_busca: list[str]
    termos_por_ciclo: int
    definicao_scrapers: list[DefinicaoScraper]
    max_scrapers_concorrentes: int = 4
    # True = roda no máximo UMA vez por dia, mesmo que o workflow peça o
    # perfil em todo ciclo (ver _perfil_ja_rodou_hoje em main.py). Mesma
    # ideia do FREQUENCIA_BAIXA das fontes, um nível acima: o foco do
    # usuário é o mercado brasileiro, e vaga remota internacional não muda
    # de hora em hora a ponto de justificar 6 varreduras por dia.
    #
    # Controlado por metadado (data do último ciclo), não pelo horário do
    # cron: o GitHub Actions atrasa a execução agendada com frequência (já
    # medido: 25 min), e amarrar "roda uma vez ao dia" a uma hora exata
    # significaria pular o dia inteiro sempre que o atraso passasse da
    # virada de hora.
    uma_vez_por_dia: bool = False
    # Só vaga com anúncio em inglês (perfil internacional, dez/2026). A
    # busca do LinkedIn na América Latina também traz vaga de empresa
    # brasileira escrita em português — essa é do perfil Brasil.
    somente_ingles: bool = False


# Regra primária: São Paulo/Grande SP (ver CIDADES em config.py — era o
# Nordeste até a virada pro escopo de produto) ou "Remoto" com mercado
# Brasil/LATAM/Portugal/Espanha aceito (ver Job.escopo_remoto).
_REGRAS_BR = RegrasFiltro(
    keywords_forte=KEYWORDS_CARGO_FORTE,
    keywords_ambiguo=KEYWORDS_CARGO_AMBIGUO,
    qualificadores_dominio=QUALIFICADORES_DOMINIO,
    ferramentas_titulo=FERRAMENTAS_TITULO,
    qualificadores_cargo=QUALIFICADORES_CARGO,
    cidades=CIDADES,
    mercados_remoto_aceitos=MERCADOS_REMOTO_ACEITOS,
    # Vaga bilíngue de mercado local existe no Brasil também ("Product
    # Owner - Francês Fluente"), então a blocklist de idioma vale nos dois
    # perfis, não só no internacional. Somada à blocklist de título
    # (ERP/sistemas, QA, automação industrial).
    termos_excluidos=IDIOMAS_NAO_FALADOS + TERMOS_EXCLUIDOS_TITULO,
    niveis_excluidos=NIVEIS_EXCLUIDOS,
    # Cláusula de não concorrência de 12 meses no contrato atual: vaga de
    # imobiliária/proptech leva desconto pesado no score, sem ser filtrada
    # (a cláusula tem prazo — ver comentário em config.py).
    setores_restritos=SETORES_RESTRITOS,
    empresas_setor_restrito=EMPRESAS_SETOR_RESTRITO,
    # Trainee só de tecnologia/IA/produto (ver QUALIFICADORES_TRAINEE).
    # aceitar_programa_nacional: o Seja Trainee não informa cidade (a
    # alocação sai na seleção) e é a única fonte que marca programa
    # nacional.
    qualificadores_trainee=QUALIFICADORES_TRAINEE,
    termos_excluidos_trainee=TERMOS_EXCLUIDOS_TRAINEE,
    empresas_trainee=EMPRESAS_TRAINEE,
    aceitar_programa_nacional=True,
    # "Product Manager Pleno" passa como cargo forte (ver config.py).
    keywords_com_nivel=KEYWORDS_CARGO_COM_NIVEL,
    niveis_que_confirmam_cargo=NIVEIS_QUE_CONFIRMAM_CARGO,
    # "Arquiteto de Soluções IA" passa; sem IA no título, não (ver config.py).
    keywords_com_ia=KEYWORDS_CARGO_COM_IA,
    termos_ia=TERMOS_IA_TITULO,
)

# Eixo secundário (Ibéria): mesma regra de cargo, cidade europeia em vez de
# brasileira. DESLIGADO — ver ATIVAR_EIXO_IBERICO_BR em config.py: usuário só
# quer vaga remota do mercado internacional, não presencial/híbrida em
# Lisboa/Madrid. Continua definido (não apagado) pra religar fácil depois.
_REGRAS_BR_IBERIA = RegrasFiltro(
    keywords_forte=KEYWORDS_CARGO_FORTE,
    keywords_ambiguo=KEYWORDS_CARGO_AMBIGUO,
    qualificadores_dominio=QUALIFICADORES_DOMINIO,
    ferramentas_titulo=FERRAMENTAS_TITULO,
    qualificadores_cargo=QUALIFICADORES_CARGO,
    cidades=CIDADES_EUROPA_IBERICA,
)

# Revelo não entrou: o portal de vagas exige login pra navegar, não dá pra
# fazer scraping público de forma confiável.
#
# Trampos SAIU depois de investigar por que rendia 0 notificação em 6 dias
# (~71 vagas brutas/ciclo com 99Jobs). Testei o parâmetro de busca (term=)
# direto na API do site com "analista de dados" e "business intelligence" —
# os dois devolveram a MESMA lista de vagas (Diretor de Arte, SDR,
# Atendimento Publicitário...), nenhuma de dados. A busca do site não
# filtra nada, é sempre o feed genérico recente; a categoria própria
# "Análise e Gestão de Dados" do site tem só 4 vagas no total, contra 226
# de "Emprego" geral (majoritariamente marketing/criação/comercial). O
# vazio vinha da FONTE (site não é de tecnologia/dados) — código do
# scraper continua em scrapers/trampos.py se algum dia mudar.
#
# 99Jobs FICOU: mesma investigação, resultado diferente. A busca por
# "analista de dados" no site retorna vaga de verdade relevante ("Analista
# de Dados Sênior" etc.) — só que presencial/híbrida em São Paulo, fora da
# lista CIDADES e sem sinal de remoto. O vazio aí vem do FILTRO de
# localização (a mesma limitação que afeta o sistema todo), não da fonte —
# remover jogaria fora uma fonte que funciona.
#
# Cadência por fonte: medido em jobradar.log + jobs.db (vagas notificadas /
# vagas brutas retornadas, somado por fonte). Gupy e LinkedIn confirmam o
# que foi medido à parte (Gupy ~2,6%); Catho, GeekHunter e 99Jobs ficam
# abaixo de 1%.
#
# ATENÇÃO: todos os percentuais acima (e a investigação de Trampos/99Jobs)
# foram medidos com o radar buscando DADOS/BI. O escopo virou produto/
# trainee — o rendimento por fonte pode mudar bastante (vaga de produto se
# concentra em LinkedIn e Gupy; programa de trainee é forte em Gupy e
# Sólides). Vale remedir antes de mexer em frequencia com base nesses
# números.
#
# WeWorkRemotelyIntlScraper reaproveitado aqui (não duplicado): é agregador
# de vaga 100% remota que cobre o mercado "remoto internacional" que
# nenhuma das 8 fontes brasileiras alcança — mesmo scraper usado no perfil
# internacional, sem nada daquele perfil hardcoded. Sem medição própria
# ainda pra essa combinação (fonte + termos em português) — FREQUENCIA_BAIXA
# até medir rendimento real.
_SCRAPERS_BR = [
    # ATS das empresas (ver scrapers/ats.py): API JSON pública, sem
    # navegador, e a única fonte que já entrega a DESCRIÇÃO da vaga junto —
    # o que faz os eixos de afinidade e barreira do score funcionarem sem
    # requisição extra. Fora do rodízio de termos de propósito: a API não
    # tem busca, então todo ciclo enxerga o catálogo completo dessas
    # empresas.
    DefinicaoScraper(AtsScraper, FREQUENCIA_ALTA, {"empresas": EMPRESAS_ATS}),
    DefinicaoScraper(GupyScraper, FREQUENCIA_ALTA),        # ~2,6% de rendimento
    DefinicaoScraper(LinkedInScraper, FREQUENCIA_ALTA),     # ~8,5% — a melhor fonte de longe
    DefinicaoScraper(SolidesScraper, FREQUENCIA_ALTA),      # ~1,1%
    # DESLIGADAS (nov/2026), código mantido em scrapers/:
    # - InfoJobs e Catho: 237 vagas na planilha e nenhuma inscrição; a
    #   Catho ainda vinha sem descrição em 110 de 110 vagas.
    DefinicaoScraper(IndeedScraper, FREQUENCIA_ALTA),       # ~1,1%
    # Seja Trainee voltou (dez/2026) filtrado: só passa programa de
    # tecnologia/IA/produto (8 de 94 no histórico, ver config.py).
    DefinicaoScraper(SejaTraineeScraper, FREQUENCIA_ALTA),
    # Alertas do LinkedIn e do Glassdoor que chegam no Gmail (dez/2026),
    # lidos pelo Apps Script da planilha — ver scrapers/email_alertas.py.
    # 10 de 11 vagas de dois alertas não estavam no banco.
    DefinicaoScraper(EmailAlertasScraper, FREQUENCIA_ALTA),
    DefinicaoScraper(GeekHunterScraper, FREQUENCIA_BAIXA),  # <1%
    DefinicaoScraper(Jobs99Scraper, FREQUENCIA_BAIXA),      # <1%, fonte confirmada funcionando
    DefinicaoScraper(WeWorkRemotelyIntlScraper, FREQUENCIA_BAIXA),  # nova, sem medição própria
]

PERFIL_BR = Perfil(
    chave="brasil",
    nome="Brasil",
    palavras_monitoradas=KEYWORDS,
    paises_pesquisados=None,
    regras=_REGRAS_BR,
    regras_eixo_secundario=_REGRAS_BR_IBERIA,
    eixo_secundario_ativo=ATIVAR_EIXO_IBERICO_BR,
    eixo_secundario_rotulo="Ibéria",
    termos_busca=TERMOS_BUSCA,
    termos_por_ciclo=TERMOS_POR_CICLO,
    definicao_scrapers=_SCRAPERS_BR,
    max_scrapers_concorrentes=4,
)


# Regra primária: só remoto ("Remote"/"Remoto" em CIDADES_INTL), mercado
# LATAM/Portugal/Espanha aceito. Cargo ambíguo passou a existir aqui também
# (ver KEYWORDS_AMBIGUO_INTL e o MEDIDO em config_intl.py: "Business
# Analyst" como cargo forte trazia BA de ERP/Salesforce/SWIFT em massa).
# Ferramenta continua sem uso nesse perfil — não houve caso que pedisse.
#
# idiomas_exigidos: sem mercado declarado, exige espanhol/português/LATAM
# no título (ver IDIOMAS_EXIGIDOS_INTL e comentário em RegrasFiltro) — a
# busca já tentava garantir isso via termo, mas nunca era reconferido na
# vaga em si.
_REGRAS_INTL = RegrasFiltro(
    keywords_forte=KEYWORDS_INTL,
    keywords_ambiguo=KEYWORDS_AMBIGUO_INTL,
    qualificadores_dominio=QUALIFICADORES_DOMINIO_INTL,
    ferramentas_titulo=[],
    qualificadores_cargo=[],
    cidades=CIDADES_INTL,
    mercados_remoto_aceitos=MERCADOS_REMOTO_ACEITOS_INTL,
    # idiomas_exigidos NÃO é mais usado (era IDIOMAS_EXIGIDOS_INTL). Ele
    # existia pra garantir relação com espanhol/português quando a vaga
    # remota não declarava mercado: sem isso, "Senior Data Analyst" remoto
    # entrava sem nenhuma ligação com o mercado-alvo. Com o perfil virando
    # "inglês ou português", a regra passou a barrar o que interessa —
    # anúncio internacional é escrito em inglês por padrão e quase nunca
    # repete a palavra "english" no título, então exigir marcador de idioma
    # rejeitaria justamente a vaga remota global dos EUA e do Reino Unido
    # que o usuário pediu pra priorizar.
    #
    # O papel dele passou pra blocklist abaixo, que é o mecanismo certo pro
    # critério novo: em vez de exigir sinal de um idioma que a vaga não
    # costuma declarar, rejeita quando o título exige uma língua que o
    # usuário não fala. O filtro de MERCADO continua intacto — vaga que
    # declara "US only" segue barrada.
    termos_excluidos=TERMOS_EXCLUIDOS_INTL + TERMOS_EXCLUIDOS_TITULO,
    # Mesmo corte de nível do perfil BR — zero inscrição em sênior/
    # especialista/liderança.
    niveis_excluidos=NIVEIS_EXCLUIDOS,
    # As regras que o perfil BR ganhou em dez/2026 valem aqui também:
    # cargo com nível ("Business Analyst Jr"/"Mid") e Arquiteto de
    # Soluções só com IA no título ("AI Solutions Architect").
    keywords_com_nivel=KEYWORDS_COM_NIVEL_INTL,
    niveis_que_confirmam_cargo=NIVEIS_QUE_CONFIRMAM_CARGO,
    keywords_com_ia=KEYWORDS_CARGO_COM_IA,
    termos_ia=TERMOS_IA_TITULO,
    # Mesma nota de setor restrito (cláusula de não concorrência).
    setores_restritos=SETORES_RESTRITOS,
    empresas_setor_restrito=EMPRESAS_SETOR_RESTRITO,
)

# Eixo secundário (Ibéria): vaga presencial/híbrida em Portugal/Espanha,
# achada de propósito (LOCATIONS_INTL busca lá) mas que CIDADES_INTL (só
# remoto) rejeitaria. DESLIGADO — mesmo motivo do eixo BR acima.
_REGRAS_INTL_IBERIA = RegrasFiltro(
    keywords_forte=KEYWORDS_INTL,
    keywords_ambiguo=KEYWORDS_AMBIGUO_INTL,
    qualificadores_dominio=QUALIFICADORES_DOMINIO_INTL,
    ferramentas_titulo=[],
    qualificadores_cargo=[],
    cidades=CIDADES_EUROPA_IBERICA,
)

# WeWorkRemotely SAIU deste perfil (nov/2026): é agregador de remoto
# global, e o perfil passou a mirar PO/PM em Lisboa e no Porto. Continua no
# perfil BR, onde o filtro de mercado só aceita remoto Brasil/LATAM.
# Dez/2026, remoto em inglês: LinkedIn na América Latina (só remoto),
# WeWorkRemotely (agregador de vaga 100% remota, volta pra cá) e o ATS de
# empresas de fora que contratam no Brasil/LATAM. O Indeed de Portugal
# saiu junto com Lisboa/Porto.
_SCRAPERS_INTL = [
    DefinicaoScraper(AtsScraper, FREQUENCIA_ALTA, {"empresas": EMPRESAS_ATS_INTL}),
    DefinicaoScraper(
        LinkedInIntlScraper, FREQUENCIA_ALTA,
        {"locations": LOCATIONS_INTL, "somente_remoto": True},
    ),
    DefinicaoScraper(WeWorkRemotelyIntlScraper, FREQUENCIA_ALTA),
]

# RELIGADO em dez/2026 mirando vaga REMOTA em inglês de empresa de fora,
# aberta pra quem está no Brasil ou na América Latina (contrato PJ/
# contractor — o usuário não precisa de visto pra isso). Antes mirava PO/PM
# presencial em Lisboa/Porto e estava desligado. Roda uma vez por dia (o
# primeiro ciclo do dia), e a lista dos horários de inscrição e a vitrine
# saem por perfil, com o nome "Internacional" no título.
PERFIL_INTL = Perfil(
    chave="internacional",
    nome="Internacional",
    palavras_monitoradas=KEYWORDS_INTL,
    paises_pesquisados=LOCATIONS_INTL,
    regras=_REGRAS_INTL,
    regras_eixo_secundario=_REGRAS_INTL_IBERIA,
    eixo_secundario_ativo=ATIVAR_EIXO_IBERICO,
    eixo_secundario_rotulo="Ibéria",
    termos_busca=TERMOS_BUSCA_INTL,
    termos_por_ciclo=TERMOS_POR_CICLO_INTL,
    definicao_scrapers=_SCRAPERS_INTL,
    max_scrapers_concorrentes=3,
    uma_vez_por_dia=True,
    somente_ingles=True,
)

PERFIS = {
    PERFIL_BR.chave: PERFIL_BR,
    PERFIL_INTL.chave: PERFIL_INTL,
}
