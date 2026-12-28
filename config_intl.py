
# Config do programa internacional (busca vaga remota fora do Brasil em
# INGLÊS ou PORTUGUÊS — os idiomas que o usuário fala; o perfil nasceu
# mirando também espanhol e foi reduzido quando ficou claro que ele não
# fala a língua). Separado do config.py de propósito —
# ver decisão registrada na conversa: misturar ia forçar o filtro de cidade
# do Nordeste e as keywords em português do JobRadar original a servir dois
# propósitos diferentes ao mesmo tempo, deixando os dois mais frágeis.
#
# Credenciais do Telegram e caminho do banco são os MESMOS do projeto
# principal (reaproveita o bot já configurado, e o dedup por link no mesmo
# jobs.db não tem risco de colisão — o id é hash do link, e vaga
# internacional nunca vai ter o mesmo link de uma vaga brasileira).
from config import (  # noqa: F401
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    DB_PATH,
    CIDADES_EUROPA_IBERICA,
    IDIOMAS_NAO_FALADOS,
)

# VIROU REMOTO EM INGLÊS (dez/2026, pedido do usuário): vaga de empresa de
# fora, remota, aberta pra quem está no Brasil ou na América Latina. Antes
# (nov/2026) o perfil mirava PO/PM presencial em Lisboa e no Porto e estava
# desligado. O usuário tem inglês avançado (Cultura Inglesa Master e imersão
# em Bournemouth) e quer focar em automação.
#
# Cargos: produto (o que ele já buscava) mais as portas de entrada que mais
# contratam latino-americano remoto e que batem com o currículo (Make,
# APIs, agentes de IA, Business Architect): automação, implantação,
# solutions/Forward Deployed, operações e Customer Success técnico.
# Trainee continua fora: não existe como vaga remota pra estrangeiro.
KEYWORDS_INTL = [
    "Product Owner",
    "Associate Product Manager",
    "Product Analyst",
    "Product Operations",
    "Dono do Produto",
    # Forward Deployed Engineer / AI deployment: ver KEYWORDS_CARGO_FORTE.
    "Forward Deployed",
    "Forward Deployment",
    "AI Deployment",
    "Deployment Strategist",
    # Operações de negócio: o que ele fez como Business Architect.
    "Business Architect",
    "Business Operations",
    "BizOps",
    "AI Operations",
    # Automação. "Automation Engineer" fica aqui com a blocklist de QA/
    # indústria (TERMOS_EXCLUIDOS_INTL): em inglês ele também é teste de
    # software e chão de fábrica.
    "AI Automation",
    "Automation Specialist",
    "Automation Consultant",
    "Automation Analyst",
    "Automation Engineer",
    "Process Automation",
    "Workflow Automation",
    "Business Automation",
    "No-Code",
    "Zapier",
    "n8n",
    # Implantação e solutions: configurar o produto no cliente, integrar
    # sistema, treinar o time. "Specialist" aqui é nome do cargo, não nível
    # (ver _COMPOSTOS_DE_CARGO em job.py).
    "Implementation Specialist",
    "Implementation Consultant",
    "Implementation Analyst",
    "Implementation Engineer",
    "Onboarding Specialist",
    "Integration Specialist",
    "Integrations Specialist",
    "Solutions Engineer",
    "Solutions Consultant",
    "Solutions Analyst",
    # Customer Success técnico. "Customer Success Manager" sozinho fica de
    # fora: é gestão de conta, sem parte técnica.
    "Customer Success Engineer",
    "Technical Customer Success",
    # Pré-vendas técnica e CRM/automação de marketing (dez/2026, as mesmas
    # áreas novas do perfil Brasil).
    "Pre-Sales Engineer",
    "Presales Engineer",
    "Marketing Automation",
    "Marketing Operations",
    "Revenue Operations",
    "RevOps",
    "CRM Analyst",
    "CRM Specialist",
    "HubSpot",
]

# MEDIDO contra as 1.168 vagas do jobs.db real: "Business Analyst" como
# cargo FORTE trazia BA de ERP/Salesforce/SWIFT em massa. Continua ambíguo
# (precisa de domínio no título) ou forte com nível (KEYWORDS_COM_NIVEL_INTL).
KEYWORDS_AMBIGUO_INTL = [
    "Product Manager",
    "Gerente de Produto",
    "Analista de Produto",
    "Analista de Produtos",
    "Business Analyst",
    "Analista de Negócios",
    "Operations Analyst",
    "Project Manager",
    "Program Manager",
    "Customer Success",
    "Sales Engineer",
    "Pre-Sales",
    "Presales",
]

# Mesmo caminho do perfil BR (KEYWORDS_CARGO_COM_NIVEL): passa sem domínio
# quando o título diz júnior/pleno ("Junior", "Jr", "Mid", "Mid-level").
KEYWORDS_COM_NIVEL_INTL = [
    "Product Manager",
    "Business Analyst",
    "Operations Analyst",
    "Customer Success",
]

# Mesmo papel do QUALIFICADORES_DOMINIO do config.py, em inglês. Nenhum
# termo aqui pode estar dentro de um cargo ambíguo acima ("business",
# "product", "operations" se autoqualificariam).
QUALIFICADORES_DOMINIO_INTL = [
    "digital",
    "saas",
    "platform",
    "plataforma",
    "startup",
    "e-commerce",
    "ecommerce",
    "fintech",
    "marketplace",
    "agile",
    "scrum",
    "tech",
    "technology",
    "technical",
    "software",
    "ai",
    "ia",
    "automation",
    "workflow",
    "no-code",
    "low-code",
    "integrations",
    "api",
    "data",
    "crm",
    "gtm",
    "revops",
]

# Busca: os cargos acima em inglês. Rodízio de TERMOS_POR_CICLO_INTL por
# dia (o perfil roda uma vez por dia), então a lista inteira passa em 2 dias.
TERMOS_BUSCA_INTL = [
    "automation specialist",
    "ai automation",
    "automation engineer",
    "workflow automation",
    "implementation specialist",
    "implementation consultant",
    "solutions engineer",
    "solutions consultant",
    "forward deployed engineer",
    "ai solutions architect",
    "customer success engineer",
    "product owner",
    "associate product manager",
    "product analyst",
    "product operations",
    "business analyst",
    "business operations",
    "no-code",
    "zapier",
    "n8n",
    "presales",
    "sales engineer",
    "customer success",
    "marketing automation",
    "revops",
    "crm",
]

# MEDIDO: filtro de cargo (KEYWORDS_INTL) nunca checou idioma — a exigência
# de espanhol/português vivia só nos TERMOS de busca acima, que casam
# contra o anúncio inteiro (LinkedIn/Indeed indexam a descrição toda, não
# só o título) e nunca são reconferidos depois. Resultado: "Senior Data
# Analyst"/"Data Analyst" remoto e sem mercado declarado passava sem
# nenhuma palavra em comum com espanhol/português/LATAM no que a gente
# guarda (título/empresa/local). Usado em Job.combina_com() só quando a
# vaga é remota SEM mercado aceito declarado (ver RegrasFiltro.idiomas_
# exigidos e comentário lá) — quando o escopo já é um país hispanofalante/
# lusófono aceito, o país é o sinal, essa lista nem entra em jogo.
#
# Mesmo vocabulário dos termos soltos acima (spanish/portuguese/latam),
# mais a grafia em espanhol/português — busca casa com anúncio em inglês
# na maioria das vezes, mas o TÍTULO que sobra pode vir em qualquer um dos
# três idiomas.
# O usuário fala português (nativo) e inglês (avançado) — espanhol não.
# Espanhol SAIU desta lista e os termos de busca em espanhol saíram junto
# (ver TERMOS_BUSCA_INTL): vaga que pede espanhol como requisito não serve,
# e ela era a maioria do que este perfil buscava, porque o pipeline nasceu
# mirando mercado hispanofalante.
#
# "english" entra com uma ressalva importante: quase todo anúncio
# internacional é escrito em inglês, então exigir a PALAVRA "english" no
# título não é filtro de idioma de verdade — é sinal de que o anúncio
# destaca o idioma (ex: "English-speaking Product Owner"). Continua valendo
# só pro caso de vaga remota SEM mercado declarado, que é quando não há
# outro sinal nenhum (ver RegrasFiltro.idiomas_exigidos).
IDIOMAS_EXIGIDOS_INTL = [
    "english",
    "portuguese",
    "português",
    "portugues",
    "brazil",
    "brasil",
    "latam",
    "latin america",
    "america latina",
    "lusofono",
    "lusófono",
]

# Vaga cujo TÍTULO exige espanhol é rejeitada mesmo passando em tudo o
# resto. Sem isso, "Product Owner (Spanish Speaker) - Remote LATAM"
# continuaria entrando pelo eixo de mercado (LATAM aceito), já que o gate
# de idioma só olha vaga sem mercado declarado.
# Blocklist do perfil internacional = a lista compartilhada de idiomas que
# o usuário não fala (ver IDIOMAS_NAO_FALADOS em config.py). Era uma lista
# própria só com espanhol; virou referência à lista comum quando ficou
# claro que o problema não era espanhol especificamente, e sim qualquer
# língua fora de português e inglês — francês, alemão, holandês e nórdicas
# aparecem bastante em vaga remota europeia.
TERMOS_EXCLUIDOS_INTL = IDIOMAS_NAO_FALADOS + [
    # "Automation" em inglês também é teste de software e automação
    # industrial (vaga real vista ao vivo: "Electrical and Automation
    # Engineer Specialist - Night Shift", "Instrumentation - Automation -
    # SCADA Specialist").
    "test automation", "qa", "sdet", "plc", "scada", "industrial",
    "electrical", "instrumentation", "controls engineer",
]

# Rodízio de termos, mesmo mecanismo do TERMOS_POR_CICLO em config.py (ver
# _proximo_bloco_termos em main.py) — só que com chave de metadados própria
# (sufixo "_internacional"), pra não colidir com o rodízio do perfil BR.
# Esse perfil nunca tinha rodízio antes de virar perfil de verdade (rodava a
# lista de termos INTEIRA todo ciclo, sem custo controlado, e nem chegava a
# rodar de fato — não estava no workflow do GitHub Actions). 27 termos x até
# 6 países/domínios por fonte já é bastante busca; bloco de 10 mantém o
# custo por ciclo parecido com o do perfil BR.
# 26 termos em 2 dias (o perfil busca uma vez por dia).
TERMOS_POR_CICLO_INTL = 13

# Mercados pesquisados por rodada de busca no LinkedIn (parâmetro location
# do endpoint). Lista enxuta de propósito — cada país aqui multiplica o
# número de buscas (termos x países), então começa pequeno e dá pra
# expandir depois que confirmar que vale o tempo de execução.
#
# "United States" e "United Kingdom" foram REMOVIDOS de propósito: mesmo com
# os termos de busca pedindo "spanish/portuguese speaker", o location filtra
# geografia, não idioma — a maioria das vagas retornadas pra EUA/Reino Unido
# é vaga comum do mercado local, que pede inglês fluente (causa raiz do
# problema relatado). O escopo agora é só América Latina + países ibéricos
# que falam espanhol/português, que é o que esse pipeline sempre quis cobrir.
#
# "Latin America"/"LATAM"/"EMEA"/"Iberia" NÃO entraram aqui — testei ao
# vivo no endpoint do LinkedIn e nenhum desses nomes de região resolve como
# location de verdade (retorna resultado genérico, sem filtrar nada, ou
# vazio). O endpoint só reconhece país/cidade específico. Por isso os
# países de LATAM entraram nominalmente, e "latam"/"latin america" como
# texto dentro do termo de busca (acima) em vez de location. "Iberia" não
# precisa de entrada própria — já é coberto por Spain + Portugal abaixo.
# Reduzida a Portugal quando o perfil passou a valer só pra vaga em inglês
# ou português: buscar em Spain/Mexico/Colombia/Argentina/Chile é procurar
# vaga do mercado local hispanofalante, que é justamente a que não serve.
# Vaga remota em inglês de qualquer país continua chegando pelo
# WeWorkRemotely (agregador global de vaga remota, ver perfis.py) e pelos
# termos com "latam"/"brazil remote", que não dependem de location.
LOCATIONS_INTL = [
    # América Latina inteira pelo geoId (ver _GEO_IDS em scrapers/linkedin.py),
    # só a passada remota. Vaga de empresa de fora aberta pro Brasil aparece
    # aqui com o local "Brazil" ou "Latin America".
    "Latin America",
]

# Sem cidade nenhuma — só remoto, de qualquer país. "Remote" cobre o termo
# em inglês (a maioria dos cards vai estar em inglês), "Remoto" cobre os
# poucos que vierem em português/espanhol.
#
# PROBLEMA que isso sozinho causava: CIDADES_INTL é uma whitelist — só
# aceita "Remote"/"Remoto" no local. Isso rejeita vaga presencial/híbrida
# em Lisboa ou Madrid mesmo quando ela é achada de propósito (via
# LOCATIONS_INTL = Portugal/Spain), porque o local não escreve "Remote"
# literalmente. Não é uma regra "excluir Portugal" — é a lógica de
# whitelist só admitir o que está na lista, o que dá no mesmo na prática.
#
# Virou allowlist de CIDADE (nov/2026): Grande Lisboa e Grande Porto, em
# português e inglês (o card do LinkedIn costuma vir "Lisbon, Lisbon,
# Portugal"). Sem "Remote"/"Remoto" de propósito — remoto global era o que
# não rendia. Vaga remota que o anúncio ancora em Lisboa/Porto continua
# passando, porque a cidade aparece no local.
CIDADES_INTL = [
    # Só remoto (dez/2026). O mercado aceito é conferido em
    # MERCADOS_REMOTO_ACEITOS_INTL; remoto sem país declarado ("Remote",
    # "Anywhere", "Worldwide") passa.
    "Remote",
    "Remoto",
]

# Ver MERCADOS_REMOTO_ACEITOS em config.py e Job.escopo_remoto/
# extrair_escopo_remoto em job.py. Duas listas com propósito DIFERENTE,
# mesma lógica de TERMOS_BUSCA/TERMOS_POR_CICLO vs KEYWORDS: LOCATIONS_INTL
# é ONDE BUSCAR (custo real — cada país multiplica busca × termo, então fica
# enxuto nos mercados que mais contratam); esta lista aqui é O QUE ACEITAR
# (custo zero — só comparação de string), então cobre TODO país
# hispanofalante/lusófono, não só os 6 de LOCATIONS_INTL. Precisa ser
# abrangente porque desde que _mercado_correspondente() virou allowlist
# estrita (ver job.py) — escopo declarado que não bate aqui é REJEITADO,
# mesmo vindo de um país que o projeto quer aceitar, então faltar um país
# aqui vira falso negativo (barra vaga boa), não falso positivo.
#
# NÃO inclui "Brasil" porque esse pipeline é justamente o de vaga remota
# FORA do Brasil (main.py/PERFIL_BR já cobre o Brasil). Vaga "Remote — US
# only"/"Remote — India"/"Remote — Vietnam" segue sendo rejeitada, agora
# inclusive quando o país não está no dicionário de job.py (ver
# MEDIDO em _mercado_correspondente).
# Só Portugal (nov/2026), junto com a virada do perfil pra Lisboa/Porto.
# Na prática quase não entra em jogo: sem "Remote" em CIDADES_INTL, o gate
# de mercado remoto nem roda (ver Job._avaliar) — fica coerente pra caso
# remoto volte a ser aceito.
# Remoto aberto pro Brasil (dez/2026). "Américas" é o "Americas Remote"/
# "AMER" de empresa americana, que inclui o Brasil. "US only", Europa,
# Índia etc. continuam barrados.
MERCADOS_REMOTO_ACEITOS_INTL = ["Brasil", "LATAM", "Américas"]

# Eixo separado pra isso, controlado por ATIVAR_EIXO_IBERICO — dá pra
# desligar sem mexer no resto do pipeline internacional (nem em
# CIDADES_INTL). Quando ativo, vaga presencial/híbrida em Portugal/Espanha
# passa também, mas marcada como "exploratória" na notificação (ver
# main_intl.py), pra distinguir de vaga remota de verdade.
# CIDADES_EUROPA_IBERICA (a lista de cidades) mudou pra config.py — o
# pipeline BR (main.py) passou a ter o mesmo eixo (ver ATIVAR_EIXO_IBERICO_BR
# lá), e as duas listas eram idênticas, então centralizei numa só pra não
# correr risco de uma mudar e a outra ficar pra trás. Esse toggle aqui
# continua LOCAL e independente do ATIVAR_EIXO_IBERICO_BR — são eixos de
# pipelines diferentes, cada um liga/desliga por conta própria.
#
# DESLIGADO: do mercado internacional, só interessa vaga remota — vaga
# presencial/híbrida em Lisboa/Madrid não é o que o usuário quer, mesmo
# achada de propósito via LOCATIONS_INTL. Continua fácil de religar depois
# (só o toggle), sem apagar nada da lista/lógica.
ATIVAR_EIXO_IBERICO = False

# Indeed usa subdomínio por país, não parâmetro de location como o
# LinkedIn. Confirmei ao vivo que es.indeed.com, pt.indeed.com e
# mx.indeed.com funcionam e trazem vaga local de verdade (ex: "Analista de
# Dados" em Lisboa, "Data Analyst" em Barcelona). co/ar/cl seguem o mesmo
# padrão de domínio mas não testei individualmente — se algum não resolver
# como esperado, o scraper só loga 0 vagas pra aquele país, não quebra o
# resto.
#
# "Estados Unidos" (www.indeed.com) e "Reino Unido" (uk.indeed.com) foram
# REMOVIDOS pelo mesmo motivo do LOCATIONS_INTL: domínio de país não filtra
# idioma, e a maioria das vagas desses dois mercados pede inglês fluente —
# era a fonte real das notificações de vaga em inglês.
#
# Mesmo aviso do Indeed BR original: tem proteção anti-bot que pode
# bloquear acesso automatizado (principalmente de IP de nuvem/datacenter),
# mesmo funcionando em teste manual.
DOMINIOS_INDEED_INTL = {
    # Só Portugal, mesma virada do LOCATIONS_INTL.
    "Portugal": "pt.indeed.com",
}


# ATS de empresa de fora (ver scrapers/ats.py). Testadas ao vivo em dez/2026:
# todas responderam e tinham vaga remota aberta pra Brasil/LATAM/Américas ou
# global. A maioria das empresas americanas testadas (Zapier, n8n, Notion,
# Vercel, Stripe...) não tinha nenhuma vaga aberta pra cá e ficou de fora.
EMPRESAS_ATS_INTL = [
    # Silver é recrutadora de latino-americano pra startup americana: tinha
    # "Forward Deployed Engineer" e "Deployed Engineer" pro Brasil.
    ("Silver (recrutadora LATAM)", "ashby", "silver"),
    ("Canonical", "greenhouse", "canonical"),
    ("GitLab", "greenhouse", "gitlab"),
    ("Supabase", "ashby", "supabase"),
    ("Customer.io", "greenhouse", "customerio"),
    ("Oyster", "ashby", "oyster"),
    ("Addi", "ashby", "addi"),
    ("Toptal", "lever", "toptal"),
    ("Twilio", "greenhouse", "twilio"),
    ("Elastic", "greenhouse", "elastic"),
    ("Turing", "greenhouse", "turing"),
]
