
import os
from dotenv import load_dotenv

load_dotenv()

# ESCOPO DO RADAR: vaga de PRODUTO (Product Owner / PM júnior / Analista de
# Produto), TRAINEE em tecnologia e o eixo adjacente de OPERAÇÕES/AUTOMAÇÃO
# (Business Analyst, Analista de Processos/Automação) — que é o que o
# currículo mostra na prática (PO na Yuca, automação via Make/APIs, rituais
# ágeis). O radar era calibrado pra Dados/BI antes; as keywords de dados
# saíram do eixo de CARGO e sobraram só como QUALIFICADORES_DOMINIO (abaixo),
# onde continuam servindo pra confirmar que um cargo ambíguo é de tech.

# Cargo forte: título que já é inequivocamente de produto/tech, sem
# possibilidade real de ser outra área. Basta bater no título.
KEYWORDS_CARGO_FORTE = [
    "Product Owner",
    "Associate Product Manager",
    "Product Analyst",
    "Product Operations",
    "Product Ops",
    "Analista de Produto Digital",
    # Plural e forma sem "de" (dez/2026): "Analista Produtos Digitais JR"
    # (Bradesco) foi inscrição dele e caía fora — "Analista de Produtos" é
    # ambíguo e "digitais" não batia "digital". "Produtos Digitais" só
    # existe em tecnologia; Sênior/Especialista/Coordenador continuam
    # barrados pelo nível. "Negócios Digitais" é o mesmo caso ("Analista
    # Negócios Digitais Pl", Caixa Vida e Previdência, também inscrição).
    "Produtos Digitais",
    "Negócios Digitais",
    "Dono do Produto",
    # Cargo que o usuário já ocupou (estagiário de Business Architect na
    # Yuca) e que descreve o que ele faz de mais distintivo: desenhar e
    # automatizar processo de operação com integração e API. Entra como
    # FORTE, não ambíguo: diferente de "Product Manager", o termo não é
    # usado fora de tecnologia/consultoria — não existe "business architect
    # de calçados". As grafias em português entram separadas porque o match
    # é por borda de palavra e nenhuma cobre a outra.
    "Business Architect",
    "Arquiteto de Negócios",
    "Arquiteta de Negócios",
    # TRAINEE SAIU da BUSCA a pedido do usuário (nov/2026): "Trainee",
    # "Trainees" e "Programa de Trainee(s)" eram cargo forte, e como
    # TERMOS_CARGO deriva de KEYWORDS, eram também termo de busca. A fonte
    # Seja Trainee saiu de perfis.py junto. NÃO é bloqueio: título com
    # trainee que bata outro cargo da lista ("Trainee Product Owner",
    # achado por outro termo) continua passando.
    # BizOps: família medida como a de melhor relação volume/concorrência
    # pro perfil dele (10 vagas júnior/pleno só nas 22 empresas do ATS,
    # contra 14 de produto, com uma fração dos candidatos). É o que ele fez
    # como Business Architect. "Analista de Operações" continua AMBÍGUO
    # abaixo — sozinho pega back-office de banco e operação de logística.
    "Business Operations",
    "BizOps",
    "Excelência Operacional",
    "Analista de Processos e Melhoria",
    # Automação e IA aplicada: o diferencial mais raro do currículo (Make,
    # APIs REST, webhooks, agente de IA com ROI medido). Volume menor, mas
    # quase nenhum concorrente pleno tem caso real.
    #
    # "Especialista em Automação" e "Especialista em Inteligência
    # Artificial" SAÍRAM: o nível "Especialista" passou a ser barrado (ver
    # NIVEIS_EXCLUIDOS abaixo), então buscar por eles só gastaria sessão de
    # busca pra trazer vaga que o filtro descarta.
    "Consultor de Automação",
    "AI Operations",
    "AI Business Operations",
    "Analista de Inteligência Artificial",
    # "Product Discovery" fica só em TERMOS_FERRAMENTA (busca), não aqui:
    # é método, não cargo — como keyword duplicaria o termo de busca (a
    # derivação TERMOS_CARGO já puxa toda KEYWORDS) e gastaria uma sessão
    # de busca à toa.
    "Analista de Automação",
    "Analista de Automações",
    "Analista de Processos e Automação",
    # Foco em automação também no Brasil (dez/2026, pedido do usuário).
    # Implantação é configurar o software no cliente e integrar sistemas,
    # a mesma família de Implementation/Forward Deployed. Implantação de
    # ERP continua fora por TERMOS_EXCLUIDOS_TITULO (erp, totvs, sap).
    # "Automation Specialist" não é nível em inglês (ver _COMPOSTOS_DE_CARGO
    # em job.py); "Especialista em Automação" continua barrado como nível.
    "Analista de Implantação",
    "Consultor de Implantação",
    "Analista de RPA",
    "AI Automation",
    "Automation Specialist",
    "Dueño de Producto",
    # Forward Deployed Engineer / AI deployment (dez/2026, pedido do usuário
    # depois de ser chamado no LinkedIn pra uma vaga dessas): quem fica do
    # lado do cliente configurando IA, integrações e orquestração de agentes
    # e conversa de negócio com a diretoria — o meio-termo técnico-comercial
    # do que ele já faz com Make, APIs e agentes. FORTE: esses nomes só
    # existem em tecnologia. "Engineer"/"Engenheiro" sozinhos continuam fora
    # (é o que mantém vaga de dev longe do radar); entra só esta família.
    # "Forward Deployed" cobre "Forward Deployed (AI/Software) Engineer";
    # "Forward Deployment" é a grafia que recrutador brasileiro usa.
    "Forward Deployed",
    "Forward Deployment",
    "AI Deployment",
    "Deployment Strategist",
    # Três áreas novas (dez/2026, pedido do usuário: "outro tipo de vaga pra
    # passar também"), escolhidas pelo histórico de Make, APIs e agentes de
    # IA e por contratarem júnior/pleno em empresa de software.
    #
    # Pré-vendas técnica: montar a demonstração e a prova de conceito pro
    # cliente. "Pré-Vendas" sozinho fica AMBÍGUO abaixo: no Brasil muitas
    # vezes é SDR (ligação de prospecção), outra profissão.
    "Pré-Vendas Técnico",
    "Pré-Vendas Técnica",
    "Engenheiro de Pré-Vendas",
    "Solutions Engineer",
    "Pre-Sales Engineer",
    "Presales Engineer",
    # Customer Success técnico e onboarding: colocar o cliente pra usar o
    # produto. "Customer Success" sozinho fica ambíguo/com nível abaixo.
    "Customer Success Técnico",
    "CS Técnico",
    "Customer Success Engineer",
    "Technical Customer Success",
    # "Analista de Customer Success" é título de empresa de software quase
    # sempre (varejo e banco chamam de atendimento/relacionamento).
    "Analista de Customer Success",
    "Analista de Sucesso do Cliente",
    "Analista de Onboarding",
    "Onboarding Specialist",
    "Analista de Implementação",
    # CRM e automação de marketing: régua de e-mail, fluxo no HubSpot/RD
    # Station, integração do CRM — automação na prática. "Analista de
    # Automação de Marketing" já passa por "Analista de Automação".
    "Analista de CRM",
    "CRM Analyst",
    "Automação de Marketing",
    "Marketing Automation",
    "Marketing Operations",
    "Marketing Ops",
    "Revenue Operations",
    "RevOps",
    "HubSpot",
]

# Cargo ambíguo: título que também é usado em vaga sem nada a ver com
# produto/tecnologia — "Trainee" existe em banco, varejo, jurídico e
# indústria; "Business Analyst" e "Analista de Negócios" existem em
# finanças, RH, operações. Só conta como match se o título TAMBÉM tiver um
# QUALIFICADORES_DOMINIO junto ("Trainee de Tecnologia", "Business Analyst
# de Produto") — é o que permite manter cargo adjacente no radar sem cada
# um virar fonte de ruído sozinho.
KEYWORDS_CARGO_AMBIGUO = [
    # "Estágio"/"Estagiário" ficam FORA: o pedido é PO/trainee, e a
    # graduação já terminou (dez/2025) — vaga de estágio seria degrau pra
    # trás, e "estágio" é um dos termos de maior volume bruto dos portais
    # (cada busca dessas custa uma sessão de navegador igual às outras).
    #
    # MEDIDO no primeiro ciclo real do escopo novo (285 vagas): "Product
    # Manager"/"Gerente de Produto" estava como cargo FORTE e 175 delas
    # (61%) eram título de PM SEM nenhum marcador de tecnologia — "Product
    # Manager – Negocio Café" (Pascual), "Product Manager Laundry" (Haier),
    # "Gerente de Produto - Calçados" (C&A), "Product Manager - Thickening"
    # (FLSmidth). Em indústria, varejo e farma essas palavras designam
    # gerente de categoria/marca, profissão diferente da de produto digital.
    # É o mesmo caso de "Business Analyst" logo abaixo, e agora usa o mesmo
    # mecanismo: só aprova com qualificador de domínio junto.
    #
    # "Product Owner" e "Associate Product Manager" continuam FORTES de
    # propósito — não existem praticamente fora de tecnologia. O custo
    # aceito aqui é perder PM de startup cujo título não cite tecnologia
    # (ex: "Product Manager - Ryz Labs"), decisão tomada com o número acima
    # na mesa.
    "Product Manager",
    "Gerente de Produto",
    "Gerente de Producto",
    "Gestor de Produto",
    "Analista de Produto",
    # Plural precisa de entrada própria: o match é por borda de palavra
    # (ver _contem_termo em job.py), então "Analista de Produto" NÃO bate
    # "Analista de Produtos".
    "Analista de Produtos",
    "Analista de Producto",
    "Assistente de Produto",
    "Business Analyst",
    "Analista de Negócios",
    # "Analista de Sistemas" SAIU: na planilha, o usuário marcou a maioria
    # como "Não gostei" e não se inscreveu em nenhuma. Também virou termo
    # excluído (TERMOS_EXCLUIDOS_TITULO), não só deixou de ser buscado.
    "Analista de Processos",
    "Analista de Operações",
    "Analista Funcional",
    "Analista de Inovação",
    "Analista de Projetos",
    "Project Manager",
    "Program Manager",
    "Analista de Performance",
    # Dez/2026, ver as três áreas novas no fim de KEYWORDS_CARGO_FORTE.
    "Pré-Vendas",
    "Pré Vendas",
    "Pre-Sales",
    "Presales",
    "Sales Engineer",
    "Engenheiro de Soluções",
    "Customer Success",
    "Sucesso do Cliente",
]

# Termo que precisa aparecer junto no título quando o cargo é ambíguo, pra
# confirmar que é vaga de produto/tecnologia e não de outra área qualquer.
# É aqui que o vocabulário de dados (dados/data/BI/SQL/analytics) continua
# vivo: não aprova vaga sozinho, mas confirma que um "Trainee"/"Business
# Analyst" está no escopo de tech.
QUALIFICADORES_DOMINIO = [
    # "produto"/"product"/"producto" NÃO entram, por mais natural que
    # pareça: desde que "Gerente de Produto" virou cargo ambíguo (ver
    # acima), a palavra "produto" está DENTRO do próprio cargo — ela se
    # autoqualificaria e o par ambíguo+qualificador nunca rejeitaria nada.
    # Qualificador aqui é marcador de DOMÍNIO (é tech?), não repetição do
    # cargo. Custo conhecido: "Trainee de Produto" sozinho deixa de passar;
    # "Trainee de Produto Digital" passa pelo "digital".
    "tecnologia",
    "tecnología",
    "technology",
    "tech",
    "ti",
    "it",
    "digital",
    "digitais",
    "software",
    "sistemas",
    "plataforma",
    "saas",
    "startup",
    "inovação",
    "automação",
    "automation",
    "ágil",
    "agile",
    "scrum",
    "growth",
    "e-commerce",
    "ecommerce",
    "marketplace",
    "fintech",
    "app",
    "mobile",
    "web",
    "cloud",
    "api",
    "crm",
    # "erp" SAIU: vaga de ERP é exatamente o que TERMOS_EXCLUIDOS_TITULO
    # barra — qualificá-la aqui e excluí-la lá seria contraditório.
    "ia",
    "ai",
    "dados",
    "data",
    "bi",
    "sql",
    "analytics",
]

# Ferramenta/framework que aparece como núcleo do título ("Analista de
# Processos - Scrum"). Só conta como match se o título TAMBÉM tiver uma
# palavra de cargo — é o espelho da regra de KEYWORDS_CARGO_AMBIGUO: lá o
# cargo é ambíguo e pede domínio, aqui a ferramenta é ambígua e pede cargo.
# Sem isso, "Scrum" sozinho aprovaria "Desenvolvedor (time Scrum)", que é
# vaga de dev, não de produto.
FERRAMENTAS_TITULO = [
    "Scrum",
    "Agile",
    "Ágil",
    "Jira",
    "No-Code",
    "Low-Code",
]

# Palavra de cargo que confirma que a vaga de ferramenta é de produto/
# processo. "desenvolvedor"/"developer"/"engenheiro" ficam FORA de
# propósito: é o que mantém vaga de dev fora do radar.
QUALIFICADORES_CARGO = [
    "analista",
    "analyst",
    "owner",
    "manager",
    "especialista",
    "specialist",
    "consultor",
    "consultant",
    "assistente",
    "coordenador",
]

KEYWORDS = KEYWORDS_CARGO_FORTE + KEYWORDS_CARGO_AMBIGUO

# Cargo ambíguo que vira FORTE quando o título diz júnior ou pleno (dez/2026,
# pedido do usuário). "Product Manager" continua ambíguo sozinho pelo MEDIDO
# acima (61% eram gerente de categoria/marca), mas quem anuncia "Product
# Manager Pleno" ou "Gerente de Produto Jr" está contratando no nível dele, e
# vaga de PM sem palavra de tecnologia no título caía fora. Já está em
# KEYWORDS (ambíguo), então já é termo de busca.
#
# "Analista de Negócios"/"Business Analyst" entraram pelo mesmo caminho (dez/
# 2026, pedido do usuário): tem alerta de "Analista de negócios" no LinkedIn,
# e "Analista de Negócios | Pleno" (iFood) caía fora por não ter palavra de
# tecnologia no título. Sem nível continuam ambíguos. "Analista Negócios" (sem
# o "de", como o alerta do iFood escreve) só aqui, não em KEYWORDS: não precisa
# virar termo de busca, a busca do portal já acha as duas grafias.
KEYWORDS_CARGO_COM_NIVEL = [
    "Product Manager",
    "Gerente de Produto",
    "Analista de Negócios",
    "Analista Negócios",
    "Business Analyst",
    # "Analista de Customer Success Jr" é vaga de empresa de software quase
    # sempre; sem nível, pede palavra de tecnologia no título.
    "Customer Success",
    "Sucesso do Cliente",
]
NIVEIS_QUE_CONFIRMAM_CARGO = ["Júnior", "Pleno"]

# Cargo que conta como FORTE quando o título também fala de IA (dez/2026,
# pedido do usuário: o LinkedIn sugeriu "Arquiteto de Soluções IA", parecido
# com Forward Deployed Engineer). "Arquiteto de Soluções" sozinho é vaga de
# infra/cloud/ERP (AWS, Salesforce, SAP) — por isso não vai como ambíguo, que
# aceitaria "cloud"/"software" de QUALIFICADORES_DOMINIO. Só passa com IA no
# título. Não entra em KEYWORDS (cada variante viraria termo de busca): a
# busca fica em TERMOS_CARGO_EXTRA.
KEYWORDS_CARGO_COM_IA = [
    "Arquiteto de Soluções",
    "Arquiteta de Soluções",
    "Arquiteto de Solução",
    "Arquiteta de Solução",
    "Solutions Architect",
    "Solution Architect",
]
# Borda de palavra (ver _contem_termo): "ia"/"ai" não batem dentro de outra
# palavra ("mumbai", "social"), por isso "GenAI" precisa de entrada própria.
TERMOS_IA_TITULO = [
    "IA",
    "AI",
    "Inteligência Artificial",
    "Artificial Intelligence",
    "GenAI",
    "LLM",
]

# Termos de busca enviados a cada site. Ficam separados das KEYWORDS de
# propósito: TERMOS_BUSCA é a rede ampla (o que é pesquisado em cada site,
# incluindo termos de ferramenta/stack pra achar vaga com título atípico),
# enquanto KEYWORDS é o filtro final e só olha o título da vaga já
# encontrada. Um termo de ferramenta (ex: "dax") só resulta em notificação
# se o TÍTULO da vaga também bater com uma keyword de cargo — isso evita
# falso positivo de vaga que só cita a ferramenta como diferencial.
#
# TERMOS_CARGO é derivado direto de KEYWORDS (em vez de mantido à mão em
# lista separada) — antes as duas listas divergiam: metade das KEYWORDS
# (ex: "Desenvolvedor BI", "BI Analyst", "Analista de Negócios") nunca era
# buscada de verdade, só existia como filtro, então só pegava essas vagas
# por sorte via outro termo. Com a derivação automática isso não pode mais
# acontecer — toda keyword nova em KEYWORDS já vira busca também.
TERMOS_CARGO_EXTRA = [
    # termos mais amplos que a keyword exata, mantidos por dar rede mais
    # larga na busca (a keyword em si é mais restrita, de propósito, pra
    # não gerar falso positivo no filtro de título).
    "product owner junior",
    "product manager junior",
    "produto digital",
    "gestão de produtos",
    # APM: só 11 vagas no histórico, mas 4 inscrições — a melhor taxa da
    # planilha. "Associate Product Manager" já vira busca pela derivação
    # abaixo; a sigla e a forma curta vão como rede extra. A sigla NÃO
    # entra em KEYWORDS: "APM" também é Application Performance Monitoring
    # (vaga de SRE/observabilidade). O título "APM (Associate Product
    # Manager)" já aprova pelo nome por extenso.
    "apm",
    "apm produto",
    "associate pm",
    "business operations",
    "analista de automacao de processos",
    "inteligencia artificial aplicada",
    # Ver KEYWORDS_CARGO_COM_IA: a regra aceita as variantes, a busca só
    # precisa das duas grafias mais comuns.
    "arquiteto de soluções ia",
    "ai solutions architect",
]

TERMOS_CARGO = sorted(set(k.lower() for k in KEYWORDS) | set(TERMOS_CARGO_EXTRA))

# Ferramenta/método como rede extra pra achar vaga com título atípico que
# nenhum termo de cargo pegaria. Continua valendo a regra geral: termo de
# ferramenta só vira notificação se o TÍTULO da vaga bater numa keyword de
# cargo (ou em FERRAMENTAS_TITULO + QUALIFICADORES_CARGO) — buscar "scrum"
# não faz vaga de dev entrar.
#
# A lista antiga era de stack de dados (sql/python/tableau/qlik/looker/
# bigquery). Saiu junto com o eixo de cargo de dados: sem "Analista de
# Dados" nas keywords, esses termos passariam a buscar muito e aprovar
# nada. O vocabulário de dados que sobrou vive em QUALIFICADORES_DOMINIO,
# onde ainda serve pra confirmar cargo ambíguo de tech.
TERMOS_FERRAMENTA = [
    "scrum",
    "product discovery",
    "automação de processos",
    "no-code",
]

TERMOS_BUSCA = TERMOS_CARGO + TERMOS_FERRAMENTA

# Medido: os TERMOS_BUSCA inteiros (hoje 42) rodando em TODO ciclo é o que
# gera as centenas de sessões de navegador por execução — o custo cresce
# linear com o tamanho da lista, e a lista só cresce (mais ainda com a
# expansão internacional puxando mais termos no radar). TERMOS_POR_CICLO é
# o tamanho do BLOCO usado por ciclo, não o total de termos — main.py roda
# um bloco por vez em rodízio (ver _proximo_bloco_termos) e avança pro
# próximo bloco no ciclo seguinte, salvando a posição no jobs.db. Isso
# desacopla custo por ciclo de tamanho da lista: dobrar TERMOS_BUSCA dobra
# quantos ciclos até cobrir tudo de novo, não o custo de cada ciclo.
TERMOS_POR_CICLO = 10

# Whitelist de local: São Paulo (capital + Grande SP/interior próximo, onde
# está concentrada praticamente toda vaga de produto do país) + Remoto.
#
# A lista era do Nordeste (Campina Grande, João Pessoa, Recife, Natal...) —
# trocada, não ampliada: o usuário mora em São Paulo. Manter as duas
# regiões só encheria a notificação de vaga presencial a 2.000 km.
#
# "São Paulo" bate tanto a capital quanto o texto de local que escreve o
# estado por extenso ("Campinas, São Paulo") — as cidades da região
# metropolitana abaixo existem pros anúncios que só citam a cidade
# ("Barueri - SP", "Alphaville").
CIDADES = [
    "Remoto",
    "São Paulo",
    "Barueri",
    "Alphaville",
    "Osasco",
    "Guarulhos",
    "Diadema",
    "Cotia",
    "Campinas",
    "Santo André",
    "São Bernardo",
    "São Caetano",
    # MEDIDO ao vivo na Gupy: o card corta o nome da cidade em ~10
    # caracteres ("Rio de Jan... - RJ", "Ribeirão P... - SP"). Cidade com
    # nome mais longo que isso nunca bateria escrita por extenso, então as
    # três acima precisam da forma cortada TAMBÉM — o match é por borda de
    # palavra (ver _contem_termo em job.py), e uma forma não cobre a outra:
    # "São Bernar" não bate "São Bernardo do Campo" (a borda cai no meio da
    # palavra) e "São Bernardo" não bate "São Bernar...".
    "Santo Andr",
    "São Bernar",
    "São Caeta",
]

# MEDIDO: "Data Analyst @ Lisboa" e "Analista de Datos @ Madrid" reprovavam
# na localização, não no cargo — CIDADES acima é whitelist só de cidade
# brasileira, e a expansão de LOCATIONS_LINKEDIN pra Argentina/Chile (ver
# abaixo) passou a trazer vaga presencial/híbrida em Portugal/Espanha de
# vez em quando junto. Lista SEPARADA (não misturada em CIDADES, que
# continua só-Brasil de propósito — ver decisão registrada na criação do
# config_intl.py) com toggle próprio, pra dar pra ligar/desligar esse eixo
# sem mexer no resto do filtro. Canônica aqui porque config_intl.py já
# importa de config.py (não o contrário) — o pipeline internacional reusa
# essa mesma lista em vez de manter uma cópia (risco de divergir, mesmo
# motivo da unificação de _contem_termo/_tem_termo).
CIDADES_EUROPA_IBERICA = [
    "Portugal",
    "Lisboa",
    "Porto",
    "Braga",
    "Espanha",
    "España",
    "Spain",
    "Madrid",
    "Barcelona",
    "Valencia",
]

# Toggle independente do ATIVAR_EIXO_IBERICO de config_intl.py — são dois
# eixos diferentes (esse aqui é do pipeline BR/main.py, aquele é do
# pipeline internacional/main_intl.py), cada um com seu próprio liga/
# desliga, mesmo compartilhando a mesma lista de cidades acima.
#
# DESLIGADO: do mercado internacional, só interessa vaga remota — vaga
# presencial/híbrida em Lisboa/Madrid (o que esse eixo notifica, marcada
# "exploratória") não é o que o usuário quer. CIDADES_EUROPA_IBERICA
# continua definida (não precisa apagar) pra caso o eixo volte a ser
# ligado depois — só o toggle muda.
ATIVAR_EIXO_IBERICO_BR = False

# LinkedInScraper é a única fonte do pipeline BR que também alcança vaga
# fora do Brasil (as outras são portais brasileiros) — mas até aqui rodava
# só com location=Brasil fixo no código (scrapers/linkedin.py:88), então
# essa "porta pra fora" nunca era usada.
#
# Mercado "casa": busca modalidade completa (presencial/híbrida + remoto),
# porque o usuário mora aqui e vaga local de verdade interessa.
LOCATIONS_LINKEDIN = ["Brasil"]

# Mercados adicionais: só busca REMOTA (f_WT=2) — vaga presencial/híbrida
# num país onde o usuário não mora não serve, então nem faz sentido gastar
# a passada nacional ali (era puro desperdício: Argentina/Chile já rodavam
# as duas passadas antes, mas a nacional nunca batia em CIDADES mesmo,
# que é só cidade brasileira). Espanhol ou português — mesmo critério do
# pipeline internacional. Lista reaproveita exatamente os países já usados
# e testados ao vivo no endpoint do LinkedIn em config_intl.py
# (LOCATIONS_INTL) — evita arriscar nome de país nunca testado (grafia
# errada ou região que o LinkedIn não resolve como location de verdade,
# como já visto com "LATAM"/"Latin America").
# VAZIO desde a virada pro escopo de produto. MEDIDO no primeiro ciclo real:
# das 285 vagas novas do perfil BRASIL, 269 (94%) tinham local fora do
# Brasil — Product Manager do mercado local de Chile, Espanha e Portugal,
# achado justamente por esta lista. Para vaga de dados em espanhol pagando
# em dólar isso fazia sentido; para PO júnior morando em São Paulo, o perfil
# BR virou um segundo perfil internacional pior que o original.
#
# Vaga remota de fora continua coberta — é exatamente o que o PERFIL_INTL
# faz (ver perfis.py), com termos e filtro de idioma próprios. A separação
# de responsabilidade entre os dois perfis é o que já existia no projeto;
# esta lista é que estava furando ela.
#
# Lista mantida vazia em vez de apagada: o LinkedInScraper aceita o
# parâmetro (locations_remoto_apenas) e religar é só repor os países.
LOCATIONS_LINKEDIN_REMOTO_APENAS = []

# Mercado que a vaga remota precisa aceitar pra contar, quando o texto de
# local DECLARA um escopo geográfico ("Remote — US only", "Remote — India").
# Ver Job.escopo_remoto/RegrasFiltro.mercados_remoto_aceitos em job.py — sem
# isso, uma vaga remota só pra outro país passava igual a uma remota de
# verdade pro Brasil. Vaga remota SEM escopo declarado no texto (a grande
# maioria) continua batendo normalmente, isso só filtra quando a fonte
# EXPLICITA um mercado incompatível.
#
# MEDIDO: Argentina/Chile/México/Colômbia ENTRAM nominalmente agora — a
# suposição de que "LATAM" cobria os quatro como guarda-chuva só valia
# enquanto extrair_escopo_remoto resolvia o texto pra "LATAM" literal.
# Depois que passou a reconhecer cidade (Buenos Aires/Santiago/Cidade do
# México/Bogotá — ver _CIDADES_MERCADO em job.py), o escopo passou a
# resolver pro PAÍS específico, não mais pro guarda-chuva — e o país
# específico nunca esteve nessa lista. Resultado: LOCATIONS_LINKEDIN_
# REMOTO_APENAS pagava o custo de buscar nesses 4 países e o filtro
# descartava tudo que a busca trazia de lá. "LATAM" continua na lista pra
# quando o texto disser isso literalmente (guarda-chuva de verdade, não
# substituto de nome de país). Portugal e Espanha entraram nominalmente
# pelo mesmo motivo, desde antes.
# Encolhida junto com LOCATIONS_LINKEDIN_REMOTO_APENAS acima, e pelo mesmo
# motivo: aceitar "Remote — Chile"/"Remote — Espanha" no perfil BR deixava
# entrar vaga do mercado local de outro país mesmo depois de parar de
# buscar lá (outras fontes também trazem). "LATAM" fica porque é
# guarda-chuva que inclui o Brasil — vaga "Remote - LATAM" contrata
# brasileiro. País hispanofalante nominalmente é o que sai.
MERCADOS_REMOTO_ACEITOS = ["Brasil", "LATAM"]

INTERVALO_MINUTOS = int(os.getenv("INTERVALO_MINUTOS", 180))

# Digest ranqueado (item 08): vaga com Job.pontuar_relevancia() >= este
# limiar notifica na hora (como sempre foi); abaixo disso, fica na fila do
# digest diário — ver _enviar_digest_diario em main.py.
#
# A medição antiga (~305 vagas do jobs.db de Dados/BI: 67% em score 6, só
# 7% >= 7) justificava limiar 7. Ela não vale mais depois da virada pro
# escopo de produto: o eixo de FERRAMENTA valia +2 com frequência no mundo
# BI ("Analista de BI - Power BI", "Analista de Dados SQL"), e título de
# produto quase nunca traz ferramenta ("Product Owner Pleno" e ponto). Isso
# desloca a distribuição inteira ~2 pontos pra baixo — com limiar 7,
# praticamente NADA notificaria na hora e o digest viraria o único canal.
#
# Limiar 6 recoloca no imediato o alvo real do pedido: PO/PM júnior-pleno
# (cargo forte 3 + senioridade alvo 2) tanto remoto (+1) quanto presencial
# em SP (+2), e trainee de tech presencial. Vaga sem senioridade no título
# ou acima do alvo (sênior/gerência) cai pro digest, que é o que se quer.
# Reavaliar com dado real depois de alguns dias rodando no escopo novo.
#
# Subiu pra 7 junto com NOTA_MINIMA = 6 (abaixo): com a nota mínima em 6,
# limiar imediato também em 6 mandaria TUDO pra notificação na hora e o
# digest ficaria vazio.
LIMIAR_DIGEST_IMEDIATO = 7

# Nota mínima pra vaga entrar na lista (Telegram + planilha). MEDIDO na
# planilha (nov/2026): vagas com nota >= 6 eram 373 de ~790 (47%) e
# continham 45 das 50 inscrições do usuário — metade da leitura, perdendo
# 5 inscrições. Vaga abaixo disso é salva como vista (pra não ser
# reavaliada todo ciclo) mas não notifica nem vai pra planilha.
NOTA_MINIMA = 6

# Hora UTC a partir da qual o digest diário pode disparar (uma vez por
# perfil, por dia — ver _enviar_digest_diario). Quem dispara de fato é o
# ciclo das 20h de Brasília (23:00 UTC); o valor fica uma hora antes de
# propósito, como folga pro atraso do GitHub Actions.
#
# Era 0 (21h de Brasília) e QUEBROU junto com a mudança do cron: o
# workflow deixou de rodar de madrugada, então nenhum ciclo passava mais
# pela meia-noite UTC e o digest só sairia pelo caminho de emergência
# ("atrasado há 2 dias"). Ao mudar o cron de novo, este valor precisa
# apontar pra uma hora em que ainda exista ciclo agendado.
DIGEST_HORA_UTC = 22

# Lista do dia (dez/2026). MEDIDO na planilha: o robô mandou ~290 vagas por
# mês e as inscrições caíram de 34 (ago) pra 11, 9 e 0 (nov) — e os botões
# 👍/👎 nunca foram usados (0 de 2.806). Volume demais, decisão demais. Com
# isto ligado, nenhuma vaga vira mensagem na hora: tudo entra na fila e sai
# UMA mensagem com as melhores antes de cada horário de inscrição (abaixo),
# cada uma com botões "✅ Me inscrevi" / "⏭️ Pular" que atualizam a planilha
# sozinhos. As outras continuam só na planilha. False = volta ao imediato +
# digest diário (DIGEST_HORA_UTC).
MODO_LISTA_DO_DIA = True

# Lista nos HORÁRIOS DE INSCRIÇÃO da agenda (dez/2026). O usuário só se
# inscreve nos horários que marcou no Google Calendar ("Inscrições em vagas
# de PO": terça 20h15 e quinta 20h, meta de 5 por sessão). A lista não sai
# mais todo dia: sai ANTECEDENCIA_LISTA_HORAS antes de cada horário (na
# prática, no ciclo das 17h), com as melhores vagas desde a lista anterior.
# Os horários vêm da agenda via Apps Script (ver utils/sessoes.py); se a
# agenda não responder, valem os de SESSOES_PADRAO (0 = segunda).
SESSOES_PADRAO = {1: (20, 15), 3: (20, 0)}
ANTECEDENCIA_LISTA_HORAS = 3
TAMANHO_LISTA_DO_DIA = 8
META_INSCRICOES_POR_SESSAO = 5
# Vaga com prazo de inscrição até daqui a N dias passa na frente da nota.
# Era 3 com a lista diária; com sessões a cada 2-5 dias, prazo que vence
# antes da próxima sessão tem que entrar nesta.
DIAS_PRAZO_URGENTE = 5
# Pontos somados à nota SÓ pra ordenar a lista, por fonte. MEDIDO no Gmail
# (dez/2026): VW, Review ALL e Mottu, três das entrevistas com gente,
# apareceram antes nos alertas do LinkedIn; a da Pilar veio do ATS da
# empresa. Na Gupy foram 44 inscrições, 16 negativas e nenhuma entrevista
# com gente em vaga de PO. Não mexe na nota da planilha nem no filtro.
BONUS_LISTA_POR_FONTE = {"LinkedIn": 2, "ATS": 2}

# Vitrine (dez/2026): o usuário quer ir olhando as vagas no dia a dia, mas
# só se inscrever nos horários da agenda. Nos dias SEM horário de inscrição
# sai uma mensagem por dia, mais visual, com as vagas novas desde a vitrine
# anterior. Não esvazia a fila: as mesmas vagas voltam na próxima lista, a
# não ser que você toque ⏭️ nelas. Sai no primeiro ciclo que termina depois
# de VITRINE_HORA_LOCAL (Brasília) — com o cron das 17h, por volta das 19h.
VITRINE_DIARIA = True
VITRINE_HORA_LOCAL = 17
VITRINE_DESTAQUES = 6
VITRINE_MAX_LINHAS = 12

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Export pra Google Sheets (ver exporters/sheets.py e o código do Apps
# Script em docs/planilha_apps_script.gs). Vazio = export desligado, e o
# resto do pipeline roda igual — é um canal EXTRA, nunca um pré-requisito:
# planilha fora do ar não pode impedir notificação nem fazer vaga ser
# perdida.
#
# A URL do web app é credencial na prática (quem tem a URL escreve na
# planilha), por isso vem de secret/.env como o token do Telegram — nunca
# hardcoded — e nunca é logada (mesmo cuidado do enviar_mensagem, ver
# MEDIDO em notifier/telegram.py sobre vazamento de token no log).
# SHEETS_TOKEN é um segundo segredo, conferido DENTRO do Apps Script: sem
# ele, qualquer um que descobrisse a URL poderia injetar linha na planilha.
SHEETS_WEBHOOK_URL = os.getenv("SHEETS_WEBHOOK_URL", "")
SHEETS_TOKEN = os.getenv("SHEETS_TOKEN", "")

# Empresas cujo quadro de vagas é lido direto do ATS (ver scrapers/ats.py).
# (nome exibido, plataforma, slug na API).
#
# DESCOBERTA ao vivo: testei ~120 empresas de tecnologia brasileiras contra
# as três APIs; estas 22 responderam. Não dá pra adivinhar — nem toda
# empresa usa uma das três, e o slug raramente é o nome óbvio (a Neon
# aparece em duas plataformas, "xpinc" é a XP, "bees" é a Ambev Tech).
# Pra acrescentar empresa nova, o teste é um GET em cada uma das três URLs
# montadas em scrapers/ats.py.
#
# QuintoAndar (greenhouse, 89 vagas) e Loft FICARAM DE FORA de propósito:
# são proptech, e o contrato atual do usuário tem cláusula de não
# concorrência de 12 meses pra mesma área (ver SETORES_RESTRITOS abaixo).
# Gastar requisição pra trazer vaga que a cláusula proíbe não faz sentido.
EMPRESAS_ATS = [
    # Fintech e serviços financeiros — o maior volume, e o setor que mais
    # contrata produto em São Paulo.
    ("Nubank", "ashby", "nubank"),
    ("Stone", "greenhouse", "stone"),
    ("C6 Bank", "greenhouse", "c6bank"),
    ("Banco Inter", "greenhouse", "inter"),
    ("XP", "greenhouse", "xpinc"),
    ("Agibank", "greenhouse", "agibank"),
    ("Neon", "lever", "neon"),
    ("Warren", "ashby", "warren"),
    ("EBANX", "greenhouse", "ebanx"),
    ("Clara", "greenhouse", "clara"),
    ("Omni", "ashby", "omni"),
    # SaaS e produto digital — menor volume, maior aderência ao perfil.
    ("VTEX", "greenhouse", "vtex"),
    ("RD Station", "greenhouse", "rdstation"),
    ("Cortex", "greenhouse", "cortex"),
    ("Jusbrasil", "greenhouse", "jusbrasil"),
    ("Arco", "greenhouse", "arcotech"),
    ("Vitta", "greenhouse", "vitta"),
    # Benefícios, marketplace e outros.
    ("Wellhub (Gympass)", "greenhouse", "gympass"),
    ("Flash", "greenhouse", "flash"),
    ("Swile", "lever", "swile"),
    ("Ambev Tech (BEES)", "greenhouse", "bees"),
    ("Wildlife Studios", "greenhouse", "wildlifestudios"),
    # Conferidas ao vivo em dez/2026 (API respondendo, com vaga de
    # produto/operações no Brasil). O ATS é a fonte com mais inscrição por
    # vaga na planilha (7 de 53, contra 8% da Gupy). QuintoAndar também
    # respondeu, mas ficou de fora: é imobiliária (SETORES_RESTRITOS).
    ("BTG Pactual", "greenhouse", "btgpactual"),  # 222 vagas, 36 de produto/operações
    ("CI&T", "lever", "ciandt"),                  # consultoria, PO/PM/Product Analyst
    ("Getnet", "greenhouse", "getnet"),           # tinha "Product Owner - PIX"
    ("Banco Pan", "greenhouse", "bancopan"),
]

# Setor em que o usuário NÃO pode aceitar vaga: o contrato atual tem
# cláusula de não concorrência de 12 meses pra mesma área, e ele trabalha
# numa proptech (locação e coliving). Vaga que bate aqui leva o desconto
# _PESO_SETOR_RESTRITO (ver job.barreira) — desconto, não filtro: a
# cláusula tem prazo, e vaga boa de imobiliária daqui a alguns meses volta
# a ser aceitável, então descartar seria perder informação.
#
# Duas frentes porque uma não cobre a outra: termo de setor pega o anúncio
# que se descreve ("plataforma de locação de imóveis"), e nome de empresa
# pega a proptech conhecida cujo anúncio não usa nenhuma dessas palavras.
SETORES_RESTRITOS = [
    # MEDIDO nas vagas reais da XP: "imobiliário"/"imobiliario" (adjetivo)
    # SAIU da lista. "Crédito imobiliário" é produto de banco e corretora,
    # citado no texto institucional de praticamente toda vaga da XP — o
    # termo marcava 6 vagas de mercado financeiro como se fossem do setor
    # proibido. Sobrou só o vocabulário que descreve o NEGÓCIO da empresa,
    # não um produto que ela vende.
    "imobiliaria", "imobiliária",
    "proptech", "real estate", "coliving", "incorporadora",
    "locacao de imoveis", "locação de imóveis",
    "aluguel de imoveis", "aluguel de imóveis",
    "compra e venda de imoveis", "compra e venda de imóveis",
    "corretor de imoveis", "corretora de imoveis",
    "administradora de condominios", "administradora de condomínios",
]

EMPRESAS_SETOR_RESTRITO = [
    "quintoandar", "quinto andar", "loft", "yuca", "emcasa", "housi",
    "apto", "lopes", "cyrela", "mrv", "tenda", "direcional", "vitacon",
    "arbo", "imovelweb", "vivareal", "viva real", "zap imoveis",
]

# Blocklist de título fora de idioma — mesma mecânica de
# IDIOMAS_NAO_FALADOS (abaixo): bate no título = REJEITA, por mais que
# cargo e cidade aprovem. MEDIDO na planilha (nov/2026): o usuário marcou a
# maioria destas como "Não gostei" e não se inscreveu em nenhuma.
# Match por borda de palavra no título normalizado (sem acento), então
# "sap" não bate "sapato" e "qa" não bate "qualidade".
TERMOS_EXCLUIDOS_TITULO = [
    # Sistemas/ERP: outra profissão com nome parecido.
    "analista de sistemas", "erp", "totvs", "sap", "protheus",
    # Automação industrial: CLP/chão de fábrica, não automação de processo
    # de negócio — "Analista de Automação" (cargo forte) segue passando.
    "automacao industrial", "automacao e controle",
    # Qualidade de software.
    "qa", "quality assurance", "tester", "teste", "testes",
    # Prospecção por telefone (dez/2026): "Pré-Vendas (SDR)" é vendas, não
    # a pré-venda técnica que entrou nas keywords.
    "sdr", "bdr", "telemarketing",
    # "Analista de Onboarding / Cadastro" (visto na 1ª rodada, dez/2026) é
    # cadastro de cliente no sistema, não onboarding de software.
    "cadastro",
]

# Nível barrado pelo título (ver _detectar_senioridade em job.py). MEDIDO
# na planilha (nov/2026): Sênior, Especialista e Liderança eram 252 vagas
# (32% da lista) e o usuário se inscreveu em zero. Antes só tiravam 2
# pontos da nota; agora a vaga nem entra.
NIVEIS_EXCLUIDOS = ["Sênior", "Especialista", "Liderança"]

# Encaixe com o currículo, mostrado na notificação e na planilha ("tem" e
# "lacunas"). NÃO mexe na nota nem no filtro: é pra decidir rápido e pra ver
# quais lacunas mais aparecem. Fonte: análise das 191 vagas de PO/PM com
# descrição (planilha Empregos - Bot, ago-nov/2026) no plano de cursos de
# 29/11/2026 — coluna "Você já tem?". Termos casados na descrição
# normalizada (sem acento), por palavra inteira.
#
# Ao fazer um curso do plano (Jira, PSPO I, CS50 Python...), mova o item
# de LACUNAS_CURRICULO pra REQUISITOS_QUE_TEM.
REQUISITOS_QUE_TEM = {
    # Termos em inglês (dez/2026): a descrição de vaga de fora vem em inglês.
    "dados e KPIs": ["kpi", "kpis", "metricas", "indicadores", "analise de dados", "dashboard", "metabase",
                     "metrics", "data analysis"],
    "SQL": ["sql", "bigquery"],
    "backlog e priorização": ["backlog", "priorizacao", "priorizar", "roadmap", "prioritization", "prioritize"],
    "Scrum/Kanban": ["scrum", "kanban", "metodologias ageis", "metodologia agil"],
    "histórias e critérios de aceite": ["historias de usuario", "user stories", "user story", "criterios de aceite", "criterios de aceitacao",
                                         "acceptance criteria"],
    "APIs e integrações": ["api", "apis", "integracao", "integracoes", "webhook", "integration", "integrations"],
    # "make" ficou de fora: em inglês é verbo ("make an impact").
    "automação (n8n/low-code)": ["n8n", "zapier", "low-code", "no-code", "lowcode", "nocode", "rpa", "automacao de processos",
                                 "process automation", "workflow automation"],
    "IA generativa": ["ia generativa", "genai", "llm", "llms", "chatgpt", "agentes de ia", "agente de ia", "inteligencia artificial",
                      "mcp", "model context protocol", "ia agentica", "agentic",
                      "generative ai", "ai agent", "ai agents", "artificial intelligence"],
    "discovery": ["discovery", "pesquisa com usuarios", "ux research", "entrevistas com usuarios",
                  "user research", "user interviews"],
    "funil e growth": ["funil", "conversao", "retencao", "growth", "funnel", "conversion", "retention"],
    "inglês": ["ingles", "english"],
}
LACUNAS_CURRICULO = {
    "Jira/Confluence": ["jira", "confluence", "azure devops"],
    "certificação de PO/ágil": ["pspo", "cspo", "psm", "pmp", "certificacao", "certification"],
    "Python": ["python"],
    "nuvem (AWS/Azure/GCP)": ["aws", "gcp", "google cloud", "cloud computing"],
}

# Trainee volta, mas SÓ de tecnologia/IA/produto (dez/2026). "Trainee"
# continua fora dos termos de busca — o que entra vem do Seja Trainee
# (programas nacionais) e do que outras fontes já trazem.
#
# MEDIDO no banco: o Seja Trainee trouxe 94 programas, todos com nota 7-8
# (latas, fazendas, agro, engenharia...), e o Next AI do Grupo OLX — trainee
# em IA, o tipo que o usuário quer — se perdeu no meio. Com os termos abaixo
# procurados no título E no link (o título do site é manchete: "Grupo OLX
# ... abre trainee com salário de R$ 12 mil" não fala de IA, mas o link é
# /trainee-next-ai-grupo-olx-...), sobram 8 de 94.
#
# Descrição NÃO entra na checagem: resumo de programa multiárea cita
# "tecnologia" entre dez áreas, o que traria o ruído de volta.
QUALIFICADORES_TRAINEE = [
    "ia", "ai", "inteligencia artificial", "machine learning",
    "tecnologia", "tech", "dados", "data", "produto", "software",
]
# Dos 8, três eram falso positivo: "QI Tech ... abre Trainee Comercial" (x2,
# "Tech" é o nome da empresa) e "Sotreq, ... tecnologia industrial, abre
# trainee" (tecnologia descreve a empresa, não o programa).
TERMOS_EXCLUIDOS_TRAINEE = ["comercial", "vendas", "industrial"]

# Trainee multiárea de empresa que o usuário quer, mesmo sem "tecnologia" no
# título. MEDIDO na planilha (dez/2026): ele se inscreveu em Itaú, Stone,
# Tractian, Mottu, Garena, Vivo e SulAmérica + Rede D'Or — e NENHUM passava
# só pelos QUALIFICADORES_TRAINEE, porque o título fala da empresa, não da
# área ("Stone lança a 20ª edição de seu programa trainee"). Somadas as de
# tecnologia/fintech do mesmo perfil. Casado no título, no link (programa
# nacional) e no campo empresa, por palavra inteira.
EMPRESAS_TRAINEE = [
    # Onde ele já se inscreveu.
    "itau", "stone", "tractian", "mottu", "garena", "vivo",
    "sulamerica", "rede d'or", "rede dor",
    # Tecnologia/fintech do mesmo perfil.
    "olx", "pagbank", "nubank", "ifood", "mercado livre", "picpay",
    "xp", "btg", "c6 bank", "cielo",
]

# Blocklist de idioma: título que exige uma língua que o usuário não fala é
# REJEITADO, por mais que cargo, cidade e mercado aprovem. Ele fala
# português (nativo) e inglês (avançado) — qualquer outra língua no título
# significa vaga que ele não pode aceitar.
#
# Vale pros DOIS perfis (aqui e no internacional): vaga bilíngue de mercado
# local existe no Brasil também ("Analista de Produto - Francês Fluente",
# "Product Owner para cliente alemão"), não é fenômeno só de vaga de fora.
#
# Grafia em português, inglês e na própria língua, porque o anúncio pode
# vir em qualquer um dos três: um anúncio brasileiro escreve "francês", um
# internacional escreve "french", e a empresa alemã às vezes escreve
# "Deutsch" no meio de um título em inglês. O match é por borda de palavra
# (ver _contem_termo em job.py), então "german" não bate "germany" nem
# "Germany-based" — o objetivo é pegar EXIGÊNCIA DE IDIOMA, não menção a
# país.
IDIOMAS_NAO_FALADOS = [
    # Espanhol — o mais frequente no radar, porque LATAM e Ibéria são
    # justamente onde o perfil internacional busca.
    "spanish", "espanol", "español", "espanhol", "castellano", "hispanohablante",
    # Línguas da Europa Ocidental, as mais comuns em vaga remota europeia.
    "french", "français", "francais", "francês", "frances", "francophone",
    "german", "deutsch", "alemão", "alemao", "allemand",
    "italian", "italiano", "italien",
    "dutch", "nederlands", "holandês", "holandes", "flemish", "vlaams",
    # Nórdicas.
    "swedish", "svenska", "sueco",
    "norwegian", "norsk", "norueguês", "noruegues",
    "danish", "dansk", "dinamarquês", "dinamarques",
    "finnish", "suomi", "finlandês", "finlandes",
    # Leste Europeu.
    "polish", "polski", "polonês", "polones",
    "czech", "čeština", "tcheco",
    "slovak", "eslovaco",
    "hungarian", "magyar", "húngaro", "hungaro",
    "romanian", "română", "romeno",
    "bulgarian", "búlgaro", "bulgaro",
    "croatian", "croata",
    "serbian", "sérvio", "servio",
    "ukrainian", "ucraniano",
    "russian", "русский", "russo",
    "greek", "grego",
    # Ásia e Oriente Médio.
    "mandarin", "cantonese", "chinese", "chinês", "chines",
    "japanese", "japonês", "japones", "nihongo",
    "korean", "coreano",
    "thai", "tailandês", "tailandes",
    "vietnamese", "vietnamita",
    "indonesian", "bahasa", "indonésio", "indonesio",
    "hindi", "urdu", "bengali", "tamil",
    "arabic", "árabe", "arabe",
    "hebrew", "hebraico",
    "turkish", "türkçe", "turco",
    "farsi", "persian", "persa",
    # Regionais da Península Ibérica — vaga em Barcelona/Bilbao/Galiza
    # costuma exigir a língua co-oficial junto do espanhol.
    "catalan", "català", "catalão", "catalao",
    "basque", "euskara", "basco",
    "galician", "galego",
    # Africanas com presença em vaga remota europeia.
    "afrikaans", "swahili",
]

# Fontes cuja página individual entrega a descrição sem navegador (JSON
# embutido no HTML — ver scrapers/descricao_comum.py). A descrição é o que
# alimenta os eixos de afinidade e barreira do score (ver
# pontuar_relevancia em job.py); sem ela, o score volta a depender só do
# título, que em vaga de produto quase não diz nada.
#
# Buscada pra TODA vaga aprovada dessas fontes, não só pras de score alto:
# são ~15 requisições por ciclo, em cima das centenas que a busca já faz, e
# sem isso o eixo de afinidade não teria o que ler no momento em que o
# score é calculado. O valor bate com Job.site.
#
# LinkedIn ficou de fora: a página da vaga lá exige sessão e tem anti-bot
# agressivo — encareceria o ciclo e arriscaria bloqueio da fonte que mais
# rende. Vaga de lá fica sem afinidade, o que é limitação conhecida do
# eixo, não julgamento sobre a vaga.
FONTES_COM_DESCRICAO = {"Gupy", "Solides"}

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "jobs.db")