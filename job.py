from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import hashlib
import re
from datetime import date
import unicodedata

# Sem ciclo: utils/geo.py importa _normalizar deste módulo DENTRO das
# funções, justamente pra este import de topo poder existir.
from utils.geo import RAIO_IDEAL_KM
from config import LACUNAS_CURRICULO, REQUISITOS_QUE_TEM


# Parâmetros de URL que SÃO o identificador da vaga (ver Job.id): Indeed
# (viewjob?jk=), Greenhouse com página de carreira própria (?gh_jid=) e
# Glassdoor (job-listing/j?jl=).
_PARAMETROS_QUE_IDENTIFICAM = ("jk", "gh_jid", "jl")


def _normalizar(texto: str) -> str:
    """Minúsculo e sem acento, pra comparação não depender de site nenhum
    escrever "Maceio"/"Maceió", "e-commerce"/"ecommerce" etc. de forma
    diferente da nossa lista de keywords/cidades."""
    sem_acento = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in sem_acento if not unicodedata.combining(c))


_PALAVRAS_PT = ("de", "para", "com", "voce", "experiencia", "vaga", "nossa", "nosso", "nao", "sao", "uma", "conhecimento")
_PALAVRAS_EN = ("the", "and", "with", "you", "experience", "our", "will", "your", "for", "are", "team", "role")


def anuncio_em_portugues(titulo: str, descricao: str) -> bool:
    """Anúncio escrito em português (perfil internacional, dez/2026).

    Conta palavras comuns de cada língua na descrição. Sem descrição, olha
    só o título atrás de nível em português ("Pleno", "Júnior", "Sênior")
    ou "Analista". "São Paulo" no título não conta: a recrutadora Silver
    escreve "Forward Deployed Engineer (Sao Paulo, BR)" em vaga em inglês.
    """
    texto = _normalizar(descricao or "")
    palavras = re.findall(r"[a-z]+", texto)
    if len(palavras) >= 40:
        pt = sum(palavras.count(p) for p in _PALAVRAS_PT)
        en = sum(palavras.count(p) for p in _PALAVRAS_EN)
        return pt > en
    # "Junior"/"Senior" sem acento também são inglês; com acento, não.
    return bool(re.search(r"(?<!\w)(pleno|analista|vaga|júnior|sênior)(?!\w)", titulo.lower()))


def _contem_termo(termo: str, texto: str, aceitar_plural: bool = False) -> bool:
    """Substring com borda de palavra, não substring cru.

    "bi" solto como substring pegava qualquer palavra que contivesse "bi" no
    meio — "bilíngue", "híbrido" (normalizado "hibrido"), "habilidade",
    "mo(bi)le", "am(bi)ente" etc. Com borda de palavra, "bi" só bate como
    palavra isolada, mas termos com espaço tipo "power bi" continuam
    funcionando igual.

    Existiam duas versões praticamente idênticas disso (_contem_termo com
    \\b e _tem_termo com (?<!\\w)/(?!\\w)) — as duas asserções de borda são
    equivalentes na prática pra qualquer termo que comece/termine em
    caractere de palavra (todo termo daqui é texto normal, então sempre é o
    caso). A única diferença real era o `s?` opcional pra plural, que virou
    o parâmetro `aceitar_plural` abaixo. Duas funções fazendo a mesma coisa
    de formas ligeiramente diferentes era risco de uma mudar (ex: corrigir
    um bug de borda) e a outra ficar pra trás, divergindo em silêncio.
    """
    sufixo = "s?" if aceitar_plural else ""
    return re.search(rf"(?<!\w){re.escape(termo)}{sufixo}(?!\w)", texto) is not None


# "Arquiteto(a) de Soluções IA", "Analista/a", "Coordenador(a)": o marcador
# grudado no fim da palavra quebrava keyword de várias palavras ("arquiteto de
# solucoes" não bate "arquiteto(a) de solucoes"). Só vale pro título no filtro;
# palavra solta, colada no fim de outra palavra.
_MARCADOR_DE_GENERO = re.compile(r"(?<=\w)(?:\((?:a|o|as|os|e|es)\)|/(?:a|as)(?!\w))")


def _sem_marcador_de_genero(texto_norm: str) -> str:
    return _MARCADOR_DE_GENERO.sub("", texto_norm)


# Vocabulário de "é vaga remota" usado no campo local. Antes só tinha
# "remot" + "home office" — "Remote" (inglês) só passava por acidente, por
# conter a substring "remot", e faltava vocabulário que não compartilha
# essa raiz: "teletrabalho" (termo padrão em Portugal), "work from home",
# "anywhere". Centralizado aqui em vez de espalhado, e documentado que
# "remot" sozinho já cobre bastante coisa por ser raiz de palavra, não uma
# palavra fixa: Remoto, Remota, Remote, Trabalho Remoto, 100% Remoto,
# Fully Remote — todas contêm "remot" em algum ponto. "Remoto"/"remota"
# em espanhol usa a mesma raiz ("trabajo remoto"), então já cobertos.
#
# MEDIDO: faltava o vocabulário que NÃO compartilha a raiz "remot" em
# espanhol — "teletrabajo" é o termo padrão no mercado espanhol (visto ao
# vivo: "España (Teletrabajo)"), "trabajo a distancia" e "desde casa"
# também aparecem soltos, sem a raiz "remot" perto. Sem isso, vaga desses
# mercados ficava sem sinal orgânico de remoto (afeta a passada nacional
# de LinkedIn/LinkedIn Intl, que só tem esse texto como fallback quando
# não há filtro nativo — ver _e_remoto em scrapers/linkedin.py e
# linkedin_intl.py) — direto no alvo do perfil internacional (Espanha +
# América Latina).
TERMOS_REMOTO = [
    "remot",  # raiz: Remoto/Remota/Remote/Trabalho Remoto/100% Remoto/Fully Remote
    "home office",
    "work from home",
    "trabalhe de casa",  # variante em português vista ao vivo no Catho
    "teletrabalho",  # português (Portugal)
    "teletrabajo",  # espanhol — termo padrão no mercado espanhol
    "trabajo a distancia",  # espanhol
    "desde casa",  # espanhol ("trabajo desde casa")
    "anywhere",
]


def _e_remoto(texto: str) -> bool:
    return any(termo in texto for termo in TERMOS_REMOTO)


# Vocabulário que, no TÍTULO da vaga, contradiz "remoto" — usado pra não
# confiar cegamente em fonte com filtro nativo de remoto (f_WT=2 do
# LinkedIn) quando ela diverge do próprio anúncio. MEDIDO em produção: 1
# de 81 vagas internacionais veio com modalidade=Remoto (via f_WT=2, o
# LinkedIn classificou como remota) mas o título dizia "Data Analyst
# (Analista de Datos) - Hybrid" — o filtro do próprio LinkedIn às vezes
# diverge do anúncio real. Como o perfil internacional só quer remoto de
# verdade, o título vence quando contradiz a classificação da fonte.
_TERMOS_TITULO_HIBRIDO = ["hybrid", "hibrido"]
_TERMOS_TITULO_PRESENCIAL = ["on-site", "onsite", "on site", "presencial"]


def _modalidade_pelo_titulo(titulo: str) -> str | None:
    """Devolve a modalidade real quando o TÍTULO contradiz "remoto"
    (Híbrido/Presencial) — None quando o título não contradiz nada (a
    classificação da fonte permanece confiável)."""
    titulo_norm = _normalizar(titulo)
    if any(termo in titulo_norm for termo in _TERMOS_TITULO_HIBRIDO):
        return "Híbrido"
    if any(termo in titulo_norm for termo in _TERMOS_TITULO_PRESENCIAL):
        return "Presencial"
    return None


# MEDIDO: "Remote — US only", "Remote — India", "Remote — Portugal" e
# "Remote — Brazil only" passavam TODOS igual no filtro, porque _e_remoto()
# só confirma que existe a raiz "remot" e para de ler ali — não olha o que
# vem depois. "Remoto" não é uma categoria única: cada uma dessas vagas só
# aceita candidato de um país/região específico, e sem separar isso o
# sistema notifica vaga que o candidato nunca conseguiria assumir. Mapa
# nome de mercado (normalizado, sem acento) -> nome canônico pra exibir/
# comparar. Não é exaustivo de propósito — cobre os países já relevantes
# pro projeto (LOCATIONS_INTL/DOMINIOS_INDEED_INTL) mais os mercados
# medidos ao vivo (US, Índia) e alguns comuns o bastante pra valer a pena.
_MERCADOS_REMOTO = {
    "us": "Estados Unidos",
    "usa": "Estados Unidos",
    "united states": "Estados Unidos",
    "estados unidos": "Estados Unidos",
    "eua": "Estados Unidos",
    "uk": "Reino Unido",
    "united kingdom": "Reino Unido",
    "reino unido": "Reino Unido",
    "india": "Índia",
    "brazil": "Brasil",
    "brasil": "Brasil",
    "portugal": "Portugal",
    "spain": "Espanha",
    "espanha": "Espanha",
    "espana": "Espanha",  # "España" já normalizado (sem ~) vira "espana"
    "mexico": "México",
    "colombia": "Colômbia",
    "argentina": "Argentina",
    "chile": "Chile",
    "canada": "Canadá",
    "germany": "Alemanha",
    "alemanha": "Alemanha",
    "latam": "LATAM",
    "latin america": "LATAM",
    "south america": "LATAM",
    # "Americas Remote" / "AMER" (dez/2026, ATS de empresa de fora): inclui
    # o Brasil, então o perfil internacional aceita. "North America" não
    # bate aqui (a chave é "americas", com borda de palavra).
    "americas": "Américas",
    "amer": "Américas",
    "america latina": "LATAM",
    "europe": "Europa",
    "europa": "Europa",
    "emea": "EMEA",
    # Resto dos países hispanofalantes/lusófonos que MERCADOS_REMOTO_ACEITOS_INTL
    # passou a aceitar — sem entrada aqui, "Remote - Peru"/"Remote - Uruguay"
    # cai no mesmo "mercado não mapeado" que qualquer país não aceito (ver
    # comentário em _mercado_correspondente), e nunca bateria contra a lista
    # aceita mesmo sendo um país que o projeto quer aceitar.
    "peru": "Peru",
    "uruguay": "Uruguai",
    "uruguai": "Uruguai",
    "paraguay": "Paraguai",
    "paraguai": "Paraguai",
    "bolivia": "Bolívia",
    "ecuador": "Equador",
    "equador": "Equador",
    "venezuela": "Venezuela",
    "costa rica": "Costa Rica",
    "panama": "Panamá",
    "guatemala": "Guatemala",
    "honduras": "Honduras",
    "el salvador": "El Salvador",
    "nicaragua": "Nicarágua",
    "dominican republic": "República Dominicana",
    "republica dominicana": "República Dominicana",
    "puerto rico": "Porto Rico",
    "porto rico": "Porto Rico",
    "cuba": "Cuba",
    "angola": "Angola",
    "mozambique": "Moçambique",
    "mocambique": "Moçambique",
    "cape verde": "Cabo Verde",
    "cabo verde": "Cabo Verde",
}

# MEDIDO: "Remoto (Porto Alegre, RS)" e "Remoto (Santiago do Cacém)"
# viravam Portugal/Chile — a chave "porto" batia via \bporto\b dentro de
# "porto alegre" (busca por substring/palavra do _mercado_correspondente),
# e "santiago" batia dentro de "santiago do cacem" pelo mesmo motivo.
# Nome de cidade curto e comum É um pedaço válido de outro nome de lugar
# bem mais vezes do que nome de país (nenhum país se chama só "porto" ou
# "santiago" por acaso, mas MUITA cidade brasileira/portuguesa começa
# assim). Por isso cidade não entra em _MERCADOS_REMOTO (busca por
# substring, adequada pra nome de país inteiro) — fica num dicionário
# separado, casado por IGUALDADE do candidato inteiro (ver
# extrair_escopo_remoto), não por substring. "Remoto (Porto Alegre, RS)"
# nem chega aqui: a sigla "RS" já resolve Brasil antes (ver
# _SIGLAS_UF_BRASIL). Isso só entra em jogo quando NÃO há sigla/país
# junto do nome — ex: "Remoto (Lisboa)" sozinho.
#
# Ainda existe ambiguidade entre PAÍSES diferentes pro mesmo nome de
# cidade (Valencia existe na Espanha E na Venezuela; Córdoba na Argentina
# E na Espanha; San José é capital da Costa Rica mas também cidade nos
# EUA) — sem base geográfica de verdade não dá pra resolver isso com
# certeza; a escolha abaixo é a leitura mais provável dado o escopo do
# projeto (mercado hispanofalante/lusófono), não uma garantia.
_CIDADES_MERCADO = {
    "lisboa": "Portugal",
    "lisbon": "Portugal",  # grafia inglesa, comum em card do LinkedIn
    "porto": "Portugal",
    "madrid": "Espanha",
    "barcelona": "Espanha",
    "valencia": "Espanha",
    "bilbao": "Espanha",
    # Comunidade autônoma/região espanhola — mesmo tratamento de cidade
    # (candidato inteiro igual à chave, sem risco de substring cruzado
    # com outro país, já que nenhuma colide).
    "catalunya": "Espanha",
    "cataluna": "Espanha",  # "Catalunya"/"Cataluña" sem acento
    "andalucia": "Espanha",
    "galicia": "Espanha",
    "pais vasco": "Espanha",
    "euskadi": "Espanha",
    "canarias": "Espanha",
    "sevilla": "Espanha",
    "malaga": "Espanha",
    "lugo": "Espanha",
    "vizcaya": "Espanha",
    "bizkaia": "Espanha",
    "guipuzcoa": "Espanha",
    "gipuzkoa": "Espanha",
    "leiria": "Portugal",
    "cidade do mexico": "México",
    "ciudad de mexico": "México",
    "guadalajara": "México",
    "monterrey": "México",
    "bogota": "Colômbia",
    "medellin": "Colômbia",
    "buenos aires": "Argentina",
    "cordoba": "Argentina",
    "santiago": "Chile",
    "lima": "Peru",
    "montevideu": "Uruguai",
    "montevideo": "Uruguai",
    "assuncao": "Paraguai",
    "asuncion": "Paraguai",
    "la paz": "Bolívia",
    "santa cruz de la sierra": "Bolívia",
    "quito": "Equador",
    "guayaquil": "Equador",
    "caracas": "Venezuela",
    "san jose": "Costa Rica",
    "cidade do panama": "Panamá",
    "panama city": "Panamá",
    "cidade da guatemala": "Guatemala",
    "guatemala city": "Guatemala",
    "tegucigalpa": "Honduras",
    "san salvador": "El Salvador",
    "managua": "Nicarágua",
    "santo domingo": "República Dominicana",
    "san juan": "Porto Rico",
    "havana": "Cuba",
    "havanna": "Cuba",
    "luanda": "Angola",
    "maputo": "Moçambique",
    "praia": "Cabo Verde",
}

# Termos que aparecem depois de "remote" mas NÃO restringem geografia —
# "Remote (Anywhere)"/"Remote - Worldwide" é remoto sem escopo nenhum,
# equivalente a não achar mercado nenhum (retorna "").
_MERCADOS_SEM_RESTRICAO = {"anywhere", "worldwide", "global"}

# Palavras de apoio que aparecem junto do nome do mercado mas não fazem
# parte dele — "US only", "Brazil based", "US timezone" — removidas antes de
# tentar casar contra _MERCADOS_REMOTO, senão "us only" nunca bateria com a
# chave "us".
_PALAVRAS_IGNORAR_ESCOPO = {
    "only", "based", "timezone", "timezones", "time", "zone", "zones",
    "somente", "apenas",
    # MEDIDO: "Greater Buenos Aires", "Medellín Metropolitan Area", "Porto
    # Metropolitan Area", "Madrid, Madrid provincia" — formato comum de
    # local do LinkedIn pra cidade da Ibéria/LATAM, mas "greater"/
    # "metropolitan"/"area"/"provincia" sobrando no meio impedia bater
    # contra _CIDADES_MERCADO (que exige igualdade do candidato inteiro).
    # NÃO é o mesmo risco do comentário abaixo sobre "Greater Seattle
    # Area" virar aceito sem querer: aqui a palavra só é REMOVIDA do
    # candidato antes de checar contra a lista fechada de cidades
    # aceitas — "seattle" continua não estando nela, então "Greater
    # Seattle Area" continua caindo em "não reconhecido" normalmente.
    "greater", "metropolitan", "metropolitana", "area", "provincia",
}

# Palavras em português que indicam descrição de ABRANGÊNCIA dentro do
# Brasil, não nome de país — ex: "Remoto (Barueri + 35 cidades)" (visto ao
# vivo em jobs.db). Sem essa lista, esse tipo de vaga nacional virava
# "escopo declarado mas não reconhecido" e era barrada pela mesma lógica
# que bloqueia país estrangeiro fora da lista aceita (ver
# extrair_escopo_remoto). Só cobre vocabulário em PORTUGUÊS de propósito —
# o equivalente em inglês ("area", "metropolitan", "county", "metro") é
# exatamente o sinal real de vaga americana sem sigla de estado explícita
# (ex: "Remote (Greater Seattle Area)", "Remote (Dallas-Fort Worth
# Metroplex)") e esse caso PRECISA continuar caindo em "não reconhecido" —
# tratá-lo como sem restrição reabriria o vazamento de vaga americana que
# esse fix inteiro existe pra fechar.
_PALAVRAS_REGIAO_BR = {"cidade", "cidades", "regiao", "distrito", "condado"}

# Separador entre a raiz "remot..." e o texto de escopo que vem depois:
# travessão/hífen ("Remote — US only", "Remote - India"), vírgula ("Remote,
# United States") ou parênteses ("Remote (Brazil only)"). Sem nenhum desses
# logo após "remot", não tem escopo textual pra ler (ex: "Remote" sozinho,
# ou "Remoto" sem complemento) — trata como sem restrição.
_PADRAO_ESCOPO_SEPARADOR = re.compile(r"remot[eoa]\w*\s*[–—\-,(:]+\s*")

# MEDIDO: quando quem confirma remoto é `modalidade` (não o separador —
# ver ramo `elif modalidade_norm in (...)` em extrair_escopo_remoto),
# `resto` vira o texto de `local` INTEIRO, sem cortar nada antes dele.
# Isso deixa vocabulário de modalidade (raiz "remot", "home office"...) e
# o placeholder "Não informado" (valor padrão de `local` em todo scraper
# que não achou o campo — Catho, Gupy, Indeed, LinkedIn, Solides, Trampos,
# WeWorkRemotely...) dentro do candidato a mercado. Nenhum dos dois é
# nome de país: local="Remoto" -> candidato "remoto"; local="Não
# informado" -> candidato "nao informado"; local="Não informado (Remoto)"
# -> candidato "nao informado (remoto)"; local="Home Office" -> candidato
# "home office" — todos caem no fallback de _mercados_correspondentes
# como "escopo desconhecido" e são BARRADOS por MERCADOS_REMOTO_ACEITOS,
# quando na verdade são vaga remota sem NENHUM escopo geográfico
# declarado (deveria ser conjunto vazio, sem restrição). 59 registros
# nesse formato sobreviviam no jobs.db só porque foram gravados quando
# `modalidade` ainda vinha vazia (o ramo modalidade nem existia). Remove
# os dois antes de montar `candidato` — ver _remover_ruido_escopo.
_PLACEHOLDER_LOCAL_AUSENTE = "nao informado"

_PADRAO_VOCABULARIO_MODALIDADE = re.compile(
    "|".join(
        r"remot\w*" if termo == "remot" else re.escape(termo)
        for termo in TERMOS_REMOTO
    )
)


def _remover_ruido_escopo(texto: str) -> str:
    """Tira vocabulário de modalidade e o placeholder de local ausente de
    um texto já normalizado (ver MEDIDO acima) — o que sobrar é candidato
    real a nome de mercado, não ruído de "isso é remoto" repetido ou "não
    sei o local"."""
    texto = _PADRAO_VOCABULARIO_MODALIDADE.sub(" ", texto)
    texto = texto.replace(_PLACEHOLDER_LOCAL_AUSENTE, " ")
    texto = texto.replace("(", " ").replace(")", " ")
    return re.sub(r"\s+", " ", texto).strip()

# MEDIDO em produção (jobs.db, fonte LinkedIn): 246 de 269 notificações
# (91%) vieram no formato "Remoto (Cidade, SIGLA)" — ex: "Remoto (New York,
# NY)", "Remoto (Austin, TX)", "Remoto (Seattle, WA)". Nenhuma batia em
# _MERCADOS_REMOTO porque esse dicionário só reconhece NOME DE PAÍS
# ("us"/"united states"/...), nunca sigla de estado — e o texto real do
# LinkedIn pra vaga remota americana quase nunca escreve "United States"
# por extenso, só a cidade-âncora + sigla de 2 letras do estado. Resultado:
# toda essa vaga passava como "remoto sem escopo declarado" (comportamento
# correto só quando de fato não há como saber o mercado) mesmo sendo
# claramente uma vaga americana — driblava MERCADOS_REMOTO_ACEITOS por
# completo. Lista das 50 siglas + DC.
_SIGLAS_ESTADOS_EUA = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id",
    "il", "in", "ia", "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms",
    "mo", "mt", "ne", "nv", "nh", "nj", "nm", "ny", "nc", "nd", "oh", "ok",
    "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut", "vt", "va", "wa", "wv",
    "wi", "wy", "dc",
}

# MEDIDO: "Remoto (Maceió, AL)", "Remoto (Belém, PA)", "Remoto (Florianópolis,
# SC)", "Remoto (Cuiabá, MT)", "Remoto (São Luís, MA)", "Remoto (Campo
# Grande, MS)" — as 27 UFs brasileiras usam sigla de 2 letras igual ao
# estado americano, e 6 delas colidem literalmente com uma sigla dos EUA
# (AL/Alabama, MA/Massachusetts, MT/Montana, MS/Mississippi, PA/Pennsylvania,
# SC/South Carolina). Sem desambiguar, toda vaga remota numa capital
# brasileira com sigla ambígua virava "Estados Unidos" e era barrada — o
# mesmo bug que motivou o fix de _SIGLAS_ESTADOS_EUA, só que na direção
# oposta.
#
# Todas as 27 siglas de UF, não só as ambíguas — cidade brasileira fora do
# Nordeste (Rio de Janeiro/RJ, São Paulo/SP...) também não tinha como bater
# em _MERCADOS_REMOTO nem na rede de segurança de CIDADES (que é só
# Nordeste, feita pra vaga presencial/híbrida, não pensada pra cobrir
# escopo de vaga remota do Brasil inteiro).
_SIGLAS_UF_BRASIL = {
    "ac", "al", "ap", "am", "ba", "ce", "df", "es", "go", "ma", "mt", "ms",
    "mg", "pa", "pb", "pr", "pe", "pi", "rj", "rn", "rs", "ro", "rr", "sc",
    "sp", "se", "to",
}

# As 6 siglas que colidem com estado americano — só nessas precisa olhar o
# nome da cidade antes de decidir Brasil vs EUA. Sigla de UF que não colide
# (RJ, SP, PE...) já resolve sozinha, nenhum estado americano usa essas.
_SIGLAS_UF_AMBIGUAS = {"al", "ma", "mt", "ms", "pa", "sc"}

# Capital de cada estado brasileiro (+DF), normalizado — usado só pra
# desambiguar as 6 siglas acima. Cobre exatamente o formato que o LinkedIn
# mostra pra vaga remota brasileira ("Remoto (Capital, UF)"), sem precisar
# de uma base de cidade completa.
_CAPITAIS_BRASIL = {
    "rio branco", "maceio", "macapa", "manaus", "salvador", "fortaleza",
    "brasilia", "vitoria", "goiania", "sao luis", "cuiaba", "campo grande",
    "belo horizonte", "belem", "joao pessoa", "curitiba", "recife",
    "teresina", "rio de janeiro", "natal", "porto alegre", "porto velho",
    "boa vista", "florianopolis", "sao paulo", "aracaju", "palmas",
}

# MEDIDO: "Monterrey, N.L.", "Cuauhtémoc, CDMX", "León, Gto.", "Ciudad
# Juárez, Chih.", "Guadalajara, Jal.", "San Luis Potosí, S.L.P." — mesmo
# formato "Cidade, SIGLA" do card americano/brasileiro, mas o LinkedIn
# nunca resolvia porque não existia sigla mexicana nenhuma cadastrada.
# Sem colisão com _SIGLAS_UF_BRASIL/_SIGLAS_ESTADOS_EUA (nenhuma bate
# igual), então checa direto, sem precisar de desambiguação por cidade
# como as 6 UFs brasileiras ambíguas. Ponto já foi removido de `texto_norm`
# antes de chegar aqui (ver extrair_escopo_remoto), então "n.l"/"s.l.p"
# chegam como "nl"/"slp".
_SIGLAS_ESTADOS_MEXICO = {
    "ags", "bc", "bcs", "cam", "chis", "chih", "coah", "col", "cdmx",
    "dgo", "gto", "gro", "hgo", "jal", "mex", "mich", "mor", "nay", "nl",
    "oax", "pue", "qro", "qroo", "slp", "sin", "son", "tab", "tamps",
    "tlax", "ver", "yuc", "zac",
}


def _mercados_correspondentes(candidato: str) -> set[str]:
    """Devolve TODOS os mercados que o candidato menciona, não só o
    primeiro.

    MEDIDO: "Remote - Brazil/LATAM" e "Remote - LATAM + Brazil" resolviam
    pra um único mercado ("Brasil"), porque a versão antiga (chamada
    _mercado_correspondente) parava no primeiro match — e a ordem de busca
    era por tamanho de chave ("brazil", 6 letras, antes de "latam", 5),
    não pela ordem em que os mercados aparecem no texto. Vaga aberta pra
    LATAM inteira (que o perfil internacional aceita) virava só "Brasil"
    (que ele rejeita de propósito), e a vaga se perdia mesmo sendo válida.
    Agora coleta todo mercado que aparece no texto — combina_com() aprova
    se qualquer um bater na lista aceita.
    """
    if not candidato or candidato in _MERCADOS_SEM_RESTRICAO:
        return set()
    encontrados = {
        nome for chave, nome in _MERCADOS_REMOTO.items()
        if re.search(rf"\b{re.escape(chave)}\b", candidato)
    }
    if encontrados:
        return encontrados
    # "Home based - Worldwide" (Canonical) sobra como "home - worldwide":
    # sem país nenhum e com "worldwide" no meio, é remoto sem restrição.
    if any(re.search(rf"\b{p}\b", candidato) for p in _MERCADOS_SEM_RESTRICAO):
        return set()
    # MEDIDO: filtro de mercado era blocklist disfarçada de allowlist —
    # país fora do dicionário (Vietnã, Nigéria, Polônia, Filipinas...)
    # devolvia conjunto vazio aqui, e conjunto vazio é tratado por
    # extrair_escopo_remoto/combina_com como "sem restrição declarada", ou
    # seja, PASSAVA pelo mesmo motivo que país aceito passava. Devolve o
    # candidato bruto num conjunto de 1 item em vez de vazio — não-vazio
    # sinaliza "escopo foi declarado no texto, só não está mapeado", o que
    # combina_com() agora trata como reprovado quando não bate a lista
    # aceita (ver RegrasFiltro.mercados_remoto_aceitos). Conjunto vazio
    # continua reservado só pra quando NÃO HÁ texto de escopo nenhum (ver
    # extrair_escopo_remoto) ou pra "Anywhere"/"Worldwide" explícito acima.
    return {candidato}


def extrair_escopo_remoto(texto_local: str, modalidade: str = "") -> set[str]:
    """Deriva o(s) mercado(s) geográfico(s) de uma vaga remota a partir do
    texto de `local`, quando a fonte expõe isso ali (ex: "Remote — US
    only", "Remote, Brazil", "Remote - LATAM + Brazil"). Retorna um
    CONJUNTO de nomes canônicos ({"Estados Unidos"}, {"Brasil", "LATAM"}...),
    um conjunto de 1 item com o texto bruto quando um escopo FOI declarado
    mas não bate em nenhum país conhecido (ex: "Remote - Vietnam" ->
    {"vietnam"} literal), ou conjunto VAZIO só quando não há NENHUM texto
    de escopo pra ler (remoto "puro", sem qualificador nenhum, ou
    "Anywhere"/"Worldwide" explícito).

    Conjunto vazio e "escopo desconhecido" são sinais DIFERENTES pra
    combina_com(): vazio é "sem restrição, aceita" (não tem base nenhuma
    pra rejeitar); qualquer conjunto não-vazio cuja INTERSEÇÃO com
    mercados_remoto_aceitos for vazia é rejeitado, mesmo quando os valores
    são país que o dicionário não reconhece — ver _mercados_correspondentes.

    MEDIDO: "Remote - Brazil/LATAM" e "Remote - LATAM + Brazil" (vaga
    aberta pra América Latina inteira) resolviam só pra "Brasil" quando a
    função devolvia um único valor — a vaga válida pro perfil
    internacional (que aceita LATAM) se perdia porque o valor sobrevivente
    era justamente o que ele rejeita de propósito. Devolver todos os
    mercados do texto, e aprovar se QUALQUER um bater na lista aceita
    (ver combina_com), resolve isso sem perder a precisão dos outros casos.

    MEDIDO: desde que modalidade virou campo próprio do Job (scraper não
    escreve mais "Remoto" dentro de `local`), toda essa extração ficava
    inalcançável pra fonte com filtro nativo — LinkedIn (f_WT=2) e
    WeWorkRemotely confirmam via `modalidade`, não mais via texto, então
    `local` chega aqui como só "New York, NY" ou "Bangalore, India", sem a
    raiz "remot" nenhuma. Sem o parâmetro `modalidade`, _PADRAO_ESCOPO_SEPARADOR
    nunca casava e a função devolvia conjunto vazio (sem restrição) pra
    QUALQUER vaga remota confirmada por campo — inclusive as americanas/
    indianas/etc que esse fix inteiro existe pra barrar. Quando não há
    separador no texto mas `modalidade` já diz remoto, trata `local`
    INTEIRO como candidato de escopo (a fonte confirmou modalidade por
    fora; o que sobra em `local` é só a âncora geográfica, sem precisar
    achar "remot" dentro dele). MEDIDO: tratar `local` inteiro sem limpar
    vocabulário de modalidade ("Remoto", "Home Office"...) nem o
    placeholder "Não informado" fazia esse vocabulário virar candidato a
    mercado — local="Remoto" resolvia pra {"remoto"}, desconhecido pra
    qualquer lista aceita, e a vaga era barrada mesmo sendo remota sem
    NENHUM escopo declarado. _remover_ruido_escopo tira os dois antes de
    montar o candidato.
    """
    texto_norm = _normalizar(texto_local)
    # MEDIDO: abreviação de estado com ponto ("N.L.", "S.L.P.", "Gto.",
    # "Chih.") sobrevivia ao _normalizar (que só mexe em caixa/acento) e
    # nunca batia contra sigla nenhuma (_SIGLAS_UF_MEXICO abaixo usa forma
    # sem ponto). Remove ponto do texto inteiro, cedo — mais simples que
    # tratar em cada abreviação/dicionário separadamente. "u.s" deixou de
    # ser alcançável em _MERCADOS_REMOTO por causa disso (a chave "us" já
    # cobre o mesmo caso), removida de lá.
    texto_norm = texto_norm.replace(".", "")
    modalidade_norm = _normalizar(modalidade)
    m = _PADRAO_ESCOPO_SEPARADOR.search(texto_norm)
    if m:
        resto = texto_norm[m.end():]
        resto = re.split(r"[)\n]", resto)[0]
    elif modalidade_norm in ("remoto", "remota"):
        resto = _remover_ruido_escopo(texto_norm)
        if not resto:
            return set()
    else:
        return set()

    # Formato "Cidade, SIGLA" (ex: "new york, ny") — a sigla de estado
    # depois da vírgula é o sinal de mercado aqui, não o nome da cidade
    # antes dela. Checa todo segmento separado por vírgula que NÃO seja o
    # primeiro (o primeiro é sempre a cidade nesse formato, nunca a sigla)
    # — ver comentário de _SIGLAS_ESTADOS_EUA acima.
    segmentos = [s.strip(" .") for s in resto.split(",")]
    cidade = segmentos[0] if segmentos else ""
    for seg in segmentos[1:]:
        # UF brasileira primeiro: só as 6 ambíguas (colidem com sigla dos
        # EUA) precisam confirmar pela cidade — ver _SIGLAS_UF_AMBIGUAS.
        # UF que não colide (RJ, SP, PE...) já resolve sozinha.
        if seg in _SIGLAS_UF_BRASIL:
            if seg not in _SIGLAS_UF_AMBIGUAS or cidade in _CAPITAIS_BRASIL:
                return {"Brasil"}
        if seg in _SIGLAS_ESTADOS_EUA:
            return {"Estados Unidos"}
        if seg in _SIGLAS_ESTADOS_MEXICO:
            return {"México"}

    # Nome de mercado por extenso também pode vir DEPOIS da cidade, não só
    # antes ("Florida, United States" — cortar no primeiro segmento, como
    # antes, jogava fora justamente o "United States" e devolvia "Florida",
    # que não bate em nenhuma chave de _MERCADOS_REMOTO). Substitui a
    # vírgula por espaço em vez de cortar, mantendo os segmentos na ordem
    # original — _mercados_correspondentes já faz busca por substring com
    # borda de palavra, então acha todo nome de mercado presente, em
    # qualquer posição.
    # MEDIDO: "08015, Barcelona, Barcelona provincia" — código postal
    # espanhol na frente vira palavra solta no candidato ("08015 barcelona
    # barcelona"), nunca bate em nenhuma chave. Puramente numérico nunca é
    # nome de mercado, então descarta direto.
    palavras = [
        p for p in resto.replace(",", " ").split()
        if p not in _PALAVRAS_IGNORAR_ESCOPO and not p.isdigit()
    ]

    # MEDIDO: formato espanhol "Cidade, Cidade provincia" (província tem o
    # mesmo nome da capital na maioria dos casos — "Madrid, Madrid
    # provincia", "Barcelona, Barcelona provincia") sobra como palavra
    # repetida depois de tirar "provincia" acima ("madrid madrid"), que
    # nunca bate IGUALDADE contra _CIDADES_MERCADO (que tem só "madrid").
    # Candidato com todas as palavras iguais colapsa pra uma só — não
    # afeta cidade composta de palavras DIFERENTES ("buenos aires",
    # "porto alegre"), só o caso degenerado de repetição.
    if len(set(palavras)) == 1:
        palavras = palavras[:1]

    candidato = " ".join(palavras).strip()

    if not candidato:
        return set()

    # "Barueri + 35 cidades" é abrangência DENTRO do Brasil, não nome de
    # país estrangeiro — ver _PALAVRAS_REGIAO_BR. Sai como conjunto vazio
    # (sem restrição) antes de chegar no fallback de "escopo desconhecido"
    # de _mercados_correspondentes, que rejeitaria isso pelo motivo errado.
    if any(p in _PALAVRAS_REGIAO_BR for p in candidato.split()):
        return set()

    # Cidade sozinha, sem sigla/país junto (ex: "Remoto (Porto Alegre)",
    # "Remoto (Lisboa)") — casamento por IGUALDADE do candidato inteiro,
    # não substring (ver comentário de _CIDADES_MERCADO acima pro motivo).
    # Capital brasileira primeiro: cobre "Porto Alegre"/"Porto Velho" sem
    # UF junto, que sem isso cairiam direto em _CIDADES_MERCADO e virariam
    # Portugal via "porto" — aqui o candidato já é a cidade inteira, então
    # não tem esse risco de substring.
    if candidato in _CAPITAIS_BRASIL:
        return {"Brasil"}
    if candidato in _CIDADES_MERCADO:
        return {_CIDADES_MERCADO[candidato]}

    return _mercados_correspondentes(candidato)


# Padrões de data confirmados ao vivo neste projeto: "Publicada em 11/08"
# (Catho) e "Há 4 meses" / "Há 3 semanas" (LinkedIn, no card de busca).
# Regex sobre o TEXTO INTEIRO do card, em vez de um seletor CSS por site —
# cada fonte marca isso de um jeito diferente (às vezes nem tag própria,
# só texto solto), e adivinhar seletor sem inspecionar o DOM ao vivo é
# arriscado (podia quebrar silenciosamente ou pegar texto errado). Regex
# sobre o texto renderizado funciona em qualquer site sem esse risco — na
# pior hipótese não acha nada e publicado_em fica "" (aceitável, "quando
# existir").
_PADRAO_DATA_ABSOLUTA = re.compile(
    r"publicad[ao]\s+(?:em|há)?\s*:?\s*"
    r"(\d{1,2}\s+de\s+\w+(?:\s+de\s+\d{2,4})?|\d{1,2}/\d{1,2}(?:/\d{2,4})?)",
    re.IGNORECASE,
)
_PADRAO_DATA_RELATIVA = re.compile(
    # Plural como sufixo opcional (dias?/semanas?/anos?), não alternativa
    # separada — "dia|dias" bate "dia" primeiro e para aí, cortando o "s"
    # de "dias" (regex não escolhe o match mais longo, escolhe o primeiro).
    r"há\s+\d+\s+(?:dias?|semanas?|m[êe]s(?:es)?|anos?)",
    re.IGNORECASE,
)
_PADRAO_HOJE_ONTEM = re.compile(r"\b(hoje|ontem)\b", re.IGNORECASE)


def extrair_data_publicacao(texto_card: str) -> str:
    """Procura sinal de data de publicação no texto renderizado de um card
    de vaga. Cobre formato absoluto ("Publicada em 11/08", "Publicada em 11
    de agosto de 2026") e relativo ("Há 4 meses"). Retorna "" quando o site
    não expõe isso no card de busca — nem toda fonte tem.
    """
    for padrao in (_PADRAO_DATA_ABSOLUTA, _PADRAO_DATA_RELATIVA, _PADRAO_HOJE_ONTEM):
        m = padrao.search(texto_card)
        if m:
            return m.group(0).strip()
    return ""


# Ordem importa: do mais específico pro mais genérico. Título não é
# filtrado por senioridade — só é classificado, pra decidir isso na hora de
# ler a notificação, não em deixar a vaga passar ou não.
_NIVEIS_SENIORIDADE = [
    # "Trainee" e "Estágio" eram um nível só ("Estágio/Trainee"). Separados
    # porque deixaram de ser equivalentes pro usuário: programa de trainee
    # em tecnologia é ALVO declarado (ver _NIVEIS_SENIORIDADE_ALVO), estágio
    # não é (graduação concluída). Um rótulo só não deixava o score
    # distinguir os dois.
    # MEDIDO nos títulos reais do Seja Trainee ("Nova Era Trainees",
    # "Programa de Trainees 2027"): sem o plural, o nível saía "Não
    # especificado" e a vaga levava +1 em vez de +2 — programa de trainee
    # perdendo ponto por causa de um "s".
    ("Trainee", (r"trainees?",)),
    # MEDIDO na vaga real "Estagiário | Product Ops" (XP, via ATS): o
    # padrão antigo (r"estagi[ao]") casava só "estagio"/"estagia" como
    # palavra inteira, então "estagiário" e "estagiária" caíam em "Não
    # especificado" e ganhavam +1 no score em vez de 0 — vaga de estágio
    # competindo de igual pra igual com vaga pleno.
    ("Estágio", (r"estagi\w*",)),
    ("Júnior", (r"junior", r"jr\.?")),
    # "Mid"/"Mid-level" é o pleno de título em inglês ("Business Analyst |
    # Mid (Remoto)", visto em alerta do usuário). Fora quando é outra coisa:
    # "Mid-Market" (segmento de cliente) e "Mid-Senior" (que cai em Sênior).
    ("Pleno", (r"pleno", r"pl\.?", r"mid(?:[-\s]?level)?(?![-/\s]*(?:market|size|sized|senior|sr)\b)")),
    ("Sênior", (r"senior", r"sr\.?", r"sênior")),
    ("Especialista", (r"especialista", r"specialist")),
    ("Liderança", (r"coordenador", r"coordenadora", r"gerente", r"manager", r"head")),
]


# Compostos em que "manager"/"gerente"/"owner" faz parte do NOME do cargo e
# não indica liderança de pessoas. MEDIDO no primeiro ciclo do escopo de
# produto: "APM (Associate Product Manager)" e "Growth Product Manager"
# eram classificados "Liderança" e levavam _PESO_SENIORIDADE_ACIMA_DO_ALVO
# (-2) — o cargo-alvo do usuário sendo penalizado como se fosse vaga de
# gestão. Só acontecia com título SEM nível explícito ("Product Manager
# Junior" já batia "Júnior" antes de chegar em Liderança, porque a ordem da
# lista vai do mais específico pro mais genérico), o que escondia o
# problema: a vaga de PM sem senioridade declarada caía de +1 ("não
# especificado", que é o que ela é) pra -2. Três pontos de diferença no
# score, exatamente na faixa que decide notificação imediata.
_COMPOSTOS_DE_CARGO = re.compile(
    r"(?:associate\s+)?product\s+(?:manager|owner)"
    r"|program\s+manager"
    r"|project\s+manager"
    r"|gerente\s+de\s+produtos?"
    r"|gerente\s+de\s+producto"
    r"|gestor\s+de\s+produtos?"
    # Em inglês, "Specialist" é muitas vezes o NOME do cargo, não o nível
    # (dez/2026, perfil internacional): "Implementation Specialist" e
    # "Automation Specialist" são cargo de entrada em empresa de software.
    # "Senior Automation Specialist" continua Sênior pelo "senior".
    r"|(?:implementation|automation|onboarding|integrations?|crm|hubspot"
    r"|pre-?\s?sales|customer\s+success)\s+specialist",
    re.IGNORECASE,
)


def _detectar_senioridade(titulo: str) -> str:
    """Classifica o nível pelo título, sem excluir nada — a ideia é decidir
    na hora de ler a notificação se vale a pena abrir o link, não descartar
    vaga automaticamente (júnior pode virar sênior lendo a descrição, e
    "PL"/"Sr" no título nem sempre reflete o que a empresa pede de verdade).

    O nome do cargo é removido antes de classificar (ver
    _COMPOSTOS_DE_CARGO): o que sobra é só o que o anúncio disse sobre
    NÍVEL. "Gerente de Vendas" continua Liderança — lá "gerente" não faz
    parte de um cargo de produto, é chefia mesmo.
    """
    titulo_norm = _COMPOSTOS_DE_CARGO.sub(" ", _normalizar(titulo))

    for nivel, padroes in _NIVEIS_SENIORIDADE:
        for padrao in padroes:
            if re.search(rf"(?<!\w){padrao}(?!\w)", titulo_norm):
                return nivel

    numeral = re.search(r"(?<!\w)(i{1,3}|iv)(?!\w)", titulo_norm)
    if numeral:
        return f"Nível {numeral.group(1).upper()}"

    return "Não especificado"


@dataclass
class RegrasFiltro:
    """Agrupa as 6 regras que Job.combina_com() usa pra decidir se uma vaga
    bate ou não. Antes eram 6 parâmetros posicionais soltos, atravessando
    job.py -> utils/filtro.py -> main.py/main_intl.py — cada regra nova
    (já foram 6: forte, ambíguo, qualificador de dados, ferramenta,
    qualificador de cargo, cidade) alongava a lista de posições, e trocar a
    ordem de dois argumentos do mesmo tipo (duas list[str] quaisquer) não dá
    erro nenhum, só passa a filtrar errado em silêncio — nada no Python
    detecta isso, já que todos os parâmetros têm o mesmo tipo. Um objeto
    único com nome em cada campo elimina esse risco: a ordem da CHAMADA
    deixa de importar (kwargs/atributos nomeados), e esquecer um campo vira
    TypeError na hora (dataclass sem default nos campos obrigatórios), não
    filtro errado descoberto só depois.
    """
    keywords_forte: list[str]
    keywords_ambiguo: list[str]
    # Era `qualificadores_dados` quando o radar só buscava vaga de dados/BI.
    # Renomeado junto com a virada pro escopo de produto/trainee: o papel do
    # campo nunca foi "dados", foi "o domínio que confirma que o cargo
    # ambíguo é do escopo certo" — o nome antigo passou a descrever o
    # conteúdo de uma configuração específica, não a regra.
    qualificadores_dominio: list[str]
    ferramentas_titulo: list[str]
    qualificadores_cargo: list[str]
    cidades: list[str]
    # Mercados aceitos pra vaga remota COM escopo geográfico explícito no
    # texto (ver Job.escopo_remoto/extrair_escopo_remoto). None = não checa
    # escopo nenhum (aceita qualquer remoto, comportamento de antes desse
    # campo existir — default seguro pra quem ainda não configurou isso).
    # Lista vazia é diferente de None: significa "só aceita remoto SEM
    # escopo declarado", rejeitando todo mercado explícito.
    mercados_remoto_aceitos: list[str] | None = None
    # MEDIDO: perfil internacional não exigia espanhol/português na vaga em
    # si — só nos TERMOS de busca (ex: "data analyst spanish speaker"), que
    # nunca eram checados de novo depois. "Senior Data Analyst"/"Data
    # Analyst" remoto e sem mercado declarado passava sem nenhuma relação
    # com o idioma, porque o resultado bateu no termo de busca (que casa
    # contra o anúncio inteiro, não só o título que a gente guarda) sem que
    # "spanish"/"portuguese"/"latam" apareça em nada que sobra depois.
    #
    # Mesma lógica de keywords_ambiguo (cargo ambíguo só conta com
    # qualificador junto): quando o escopo já é um país que fala espanhol/
    # português (ver mercados_remoto_aceitos), o PAÍS é o próprio sinal de
    # idioma — não precisa achar a palavra no título também. Só entra em
    # jogo quando a vaga é remota SEM mercado declarado (escopo vazio, não
    # tem como saber o país), aí sim o título precisa mencionar idioma/
    # mercado hispanofalante-lusófono explicitamente. None = não checa
    # (BR não precisa — fonte já é 100% brasileira/portuguesa).
    idiomas_exigidos: list[str] | None = None
    # Blocklist de título: bate = REJEITA, por mais que o resto aprove.
    # Todo o resto do filtro é allowlist (precisa de sinal positivo pra
    # entrar); isso é o inverso, e existe pro caso em que o problema não é
    # falta de sinal bom e sim presença de sinal ruim — hoje, vaga que exige
    # espanhol no perfil internacional (o usuário fala português e inglês).
    # Sem isso, "Product Owner (Spanish Speaker) - Remote LATAM" entrava
    # pelo eixo de mercado, porque o gate de idioma só olha vaga SEM mercado
    # declarado. None = não rejeita nada por título.
    termos_excluidos: list[str] | None = None
    # Setor que o usuário não pode aceitar por cláusula contratual, e
    # empresas conhecidas dele (ver SETORES_RESTRITOS/
    # EMPRESAS_SETOR_RESTRITO em config.py). Não filtra: desconta no score
    # (ver Job.barreira). Vive em RegrasFiltro, e não como constante de
    # módulo, pelo mesmo motivo de todo o resto — é DADO de perfil, e o
    # motor não deve ter opinião sobre o setor de ninguém.
    # Programa de trainee nacional não anuncia cidade — a alocação é
    # definida durante a seleção. Sem isso, o filtro de cidade (allowlist
    # de São Paulo + Grande SP) descartaria 100% do que a fonte de
    # programas de trainee traz. True = aceita vaga marcada como
    # Job.programa_nacional mesmo sem cidade reconhecida.
    aceitar_programa_nacional: bool = False
    setores_restritos: list[str] | None = None
    empresas_setor_restrito: list[str] | None = None
    # Nível (ver _detectar_senioridade) que REJEITA a vaga — blocklist
    # como termos_excluidos, só que pelo nível classificado em vez de
    # palavra solta. Antes Sênior/Especialista/Liderança só perdiam pontos
    # no score; a planilha mostrou zero inscrição nesses níveis (ver
    # NIVEIS_EXCLUIDOS em config.py). None = não barra nível nenhum.
    niveis_excluidos: list[str] | None = None
    # Trainee só de tecnologia/IA/produto (ver QUALIFICADORES_TRAINEE em
    # config.py): título com "trainee" passa quando o título — ou o link,
    # em programa nacional, cujo título é manchete — tem um desses termos,
    # e nenhum de termos_excluidos_trainee. None = trainee não tem caminho
    # próprio (só passa se outra keyword aprovar o título).
    qualificadores_trainee: list[str] | None = None
    termos_excluidos_trainee: list[str] | None = None
    # Empresa cujo trainee interessa mesmo sendo multiárea (ver
    # EMPRESAS_TRAINEE em config.py). Mesmo lugar de busca dos
    # qualificadores, mais o campo empresa.
    empresas_trainee: list[str] | None = None
    # Cargo que conta como FORTE quando o título também diz o nível (ver
    # KEYWORDS_CARGO_COM_NIVEL em config.py): "Product Manager Pleno" passa
    # sem precisar de qualificador de tecnologia; "Product Manager" sozinho
    # continua ambíguo. None = não tem esse caminho.
    keywords_com_nivel: list[str] | None = None
    niveis_que_confirmam_cargo: list[str] | None = None
    # Cargo que conta como FORTE quando o título também fala de IA (ver
    # KEYWORDS_CARGO_COM_IA em config.py): "Arquiteto de Soluções IA" passa,
    # "Arquiteto de Soluções Cloud" não. None = não tem esse caminho.
    keywords_com_ia: list[str] | None = None
    termos_ia: list[str] | None = None


@dataclass
class _Avaliacao:
    """Resultado intermediário de Job._avaliar() — reaproveitado por
    combina_com() (filtro, decide passa/não passa) e pontuar_relevancia()
    (score, só ordena o que já passou). Extraído pra um lugar só depois de
    escopo_rejeitado_por_mercado ter precisado refazer parte da mesma conta
    separadamente (ver MEDIDO lá) — mais um método calculando a mesma coisa
    de outro jeito é exatamente o padrão que já causou bug real nesta base
    (ver extrair_escopo_remoto)."""
    aprovada: bool
    bate_forte: bool
    bate_ambiguo: bool
    bate_ferramenta: bool
    bate_trainee_tech: bool
    bate_remoto: bool
    escopos: set[str]
    mercado_confirmado: bool  # escopo bateu explicitamente um mercado aceito
    idioma_bateu_titulo: bool


# Pesos do score de relevância (pontuar_relevancia, máximo 10) — soma
# simples, sem aprendizado de máquina: o conjunto de sinais é pequeno (5) e
# o peso de cada um já é conhecido, não precisa de modelo pra isso. NÃO é
# filtro — só ordena o que já passou combina_com(). MEDIDO: com ~320
# vaga/dia aprovada (item 01 do perfil internacional sozinho já passou de
# 10/dia pra isso), toda vaga chegava com o mesmo destaque no Telegram, a
# ideal e a tolerável lado a lado sem diferença nenhuma.
_PESO_CARGO_FORTE = 3
_PESO_CARGO_AMBIGUO = 2
_PESO_SENIORIDADE_ALVO = 2
_PESO_SENIORIDADE_NEUTRA = 1  # título sem nível classificável — não penaliza por falta de informação
# MEDIDO: classificar sem excluir (ver docstring de _detectar_senioridade)
# continua certo, mas 0 pontos pra Sênior/Especialista/Liderança tratava
# "acima do alvo" igual a "não deu pra saber" — as duas ficavam empatadas
# no score. Medido contra as 780 vagas do jobs.db real: 25% classificam
# Sênior/Especialista/Liderança, 65% não especificado, só 5,5%
# Júnior/Pleno — sem separar os dois grupos de zero pontos, a maioria das
# vagas realmente no alvo não se destacava de vaga acima do alvo nenhuma.
# Peso negativo simétrico ao bônus (+2/-2): puxa pra baixo sem excluir —
# a vaga continua passando por combina_com() e notificando (imediata ou no
# digest), só cai mais no ranking.
_PESO_SENIORIDADE_ACIMA_DO_ALVO = -2
_PESO_MERCADO = 2
_PESO_MERCADO_NAO_CONFIRMADO = 1  # remota sem mercado declarado no texto (aceita por padrão, sem confirmar)

# Deslocamento, só pra vaga presencial/híbrida (ver utils/geo.py). O
# usuário declarou raio confortável de 11 km. Antes isso era desconto
# somado por fora do eixo de mercado; virou o próprio eixo de LOCAL, com
# resultado numérico idêntico (vaga a 27 km valia 2-2=0, hoje vale 0
# direto) e uma conta a menos pra explicar. Distância desconhecida não
# desconta nada, mesma regra de "não penalizar por falta de informação".
_LIMITE_DISTANCIA_LONGE_KM = 20

# MEDIDO nas 10 vagas que o usuário mandou analisar: ágil, backlog,
# histórias de usuário e comunicação com stakeholders aparecem em 8 a 10
# delas. São pré-requisito de qualquer vaga de PO — pontuar isso não
# separa nada, só empurra todo mundo pro mesmo número (foi exatamente o
# que aconteceu: quase toda vaga aprovada empatava em 6).
#
# O que SEPARA é o que é raro no mercado e o usuário tem: integração via
# API (4 das 10, e "diferencial" em duas), automação de processo, IA
# aplicada, análise de dados própria (Power BI/SQL/Looker), discovery com
# usuário e métrica de experiência (NPS/CX). Cada grupo presente na
# descrição vale 1 ponto, teto de 3 — o teto existe pra vaga que cita tudo
# não estourar a escala.
_GRUPOS_AFINIDADE = {
    "ia": (
        "inteligencia artificial", "artificial intelligence", "ia generativa",
        "genai", "llm", "chatgpt", "openai", "copilot", "chatbot", "agente de ia",
        "generative ai", "ai agent", "ai agents",
    ),
    "automacao": (
        "automacao", "automation", "no-code", "low-code", "nocode", "lowcode",
        "make", "zapier", "n8n", "rpa", "workflow",
    ),
    "integracao": ("api", "apis", "integracao", "integracoes", "webhook", "webhooks", "integration", "integrations"),
    "dados": (
        "power bi", "powerbi", "looker", "metabase", "bigquery", "sql",
        "analytics", "kpi", "kpis", "metricas", "dashboard", "dashboards", "metrics",
    ),
    "discovery": (
        "discovery", "pesquisa com usuario", "entrevista", "entrevistas",
        "hipotese", "hipoteses", "validacao", "ux research",
        "user research", "user interviews", "hypothesis",
    ),
    "experiencia": (
        "nps", "csat", "jornada do cliente", "experiencia do cliente", "cx",
        "customer journey", "customer experience",
    ),
}
_TETO_AFINIDADE = 3

# O espelho da afinidade: o que a vaga pede e o usuário NÃO tem. Não
# filtra (a vaga continua chegando), só empurra pra baixo do ranking, pra
# ele gastar energia primeiro no que tem chance real.
#
# Anos de experiência: ele é PO desde jan/2026. Vaga pedindo 5+ anos é
# outra faixa, e o número aparece com frequência na descrição — é o sinal
# mais confiável de "não é pra mim" que dá pra extrair de texto.
# "years" (dez/2026): o perfil internacional traz descrição em inglês
# ("5+ years of experience", "5 to 8 years").
_PADRAO_ANOS_ALTOS = re.compile(
    r"(?<!\w)([5-9]|1\d)\s*\+?\s*(?:(?:a|to|-)\s*\d+\s*)?(?:anos?|years?)(?!\w)"
)
_PESO_ANOS_ALTOS = -2

# Certificação: PSPO/CSPO/SAFe/PMP aparecem em 2 das 10, e ele não tem
# nenhuma. Vale -1 (e não -2) porque na maioria das vezes vem listada como
# diferencial, não como corte.
# "safe" ficou FORA depois de dar falso positivo na vaga real da Gauge:
# lá o texto lista "Metodologias Ágeis (Scrum, Kanban, SAFe, Lean e etc)",
# que é menção a framework, não exigência de certificado. Os que sobraram
# são siglas que só existem como nome de certificação.
_TERMOS_CERTIFICACAO = ("pspo", "cspo", "pmp", "psm", "certificacao scrum")
_PESO_CERTIFICACAO = -1

# Setor que o contrato atual do usuário proíbe por 12 meses (cláusula de
# não concorrência; ele trabalha numa proptech). É a barreira mais dura da
# lista — as outras custam esforço, essa é impedimento legal — mas segue
# sendo DESCONTO e não filtro, porque a cláusula tem prazo: daqui a alguns
# meses a mesma vaga volta a ser aceitável, e descartar agora apagaria a
# informação de que ela existe.
_PESO_SETOR_RESTRITO = -3

# Prioridade definida pelo usuário: Trainee, Júnior e Pleno pontuam o teto
# de senioridade (bônus). Sênior/Especialista/Liderança pontuam negativo
# (acima do alvo, deságio). Estágio fica neutro-baixo — nem é o alvo (a
# graduação já terminou) nem é o problema de "vaga tolerável demais" que
# motivou o deságio. Nada disso é filtro — a vaga ainda notifica, só muda a
# posição no ranking (imediata vs. digest, topo vs. fundo).
#
# Trainee entrou no ALVO junto com a virada pro escopo de produto: o pedido
# passou a ser explicitamente "vaga de PO ou trainee", então programa de
# trainee em tecnologia deixou de ser volume marginal e virou destino.
_NIVEIS_SENIORIDADE_ALVO = {"Trainee", "Júnior", "Pleno"}
_NIVEIS_SENIORIDADE_ACIMA_DO_ALVO = {"Sênior", "Especialista", "Liderança"}


@dataclass
class Job:
    titulo: str
    empresa: str
    local: str
    link: str
    site: str
    # Data anunciada pela FONTE (não a data em que o JobRadar achou a vaga —
    # essa já existe em vagas_vistas.encontrada_em). Sem isso não dá pra
    # medir latência real (quanto tempo entre a vaga ser publicada e o
    # JobRadar notificar) nem priorizar vaga recente na notificação. Formato
    # livre (string), porque cada site anuncia diferente — data absoluta
    # ("11/08", "11 de agosto de 2026"), timestamp ISO (Trampos), ou texto
    # relativo ("Há 4 meses", "Contratando agora"). Normalizar tudo pra um
    # formato único exigiria parser por site (relativo→absoluto), fora do
    # escopo agora — string crua já é suficiente pra exibir na notificação e
    # é o que a fonte realmente disse. "" quando o site não expõe a data.
    publicado_em: str = ""
    # Modalidade (Remoto/Híbrido/Presencial) como campo PRÓPRIO, preenchido
    # pelo scraper na hora da extração. Antes vivia embutida dentro do texto
    # de `local` (ex: "São Paulo - SP (Remoto)") e era redetectada por
    # substring toda vez que combina_com() rodava — inclusive mais de uma
    # vez pra mesma vaga, quando o pipeline internacional roda a mesma lista
    # de vagas contra CIDADES_INTL e depois CIDADES_EUROPA_IBERICA. Detectar
    # uma vez, na fonte, e guardar aqui elimina o retrabalho e mantém
    # `local` só com informação de localização de verdade. Valores usados:
    # "Remoto", "Híbrido", "Presencial", ou "" quando a fonte não expõe.
    modalidade: str = ""
    # MEDIDO: WeWorkRemotelyIntlScraper preenche `local` com a SEDE da
    # empresa (".new-listing__company-headquarters"), não o mercado onde a
    # vaga contrata — o site é 100% remoto por definição, sede não diz nada
    # sobre de onde a empresa aceita candidato. Depois que
    # extrair_escopo_remoto passou a usar `local` inteiro como escopo
    # quando `modalidade` já confirma remoto (ver Job.escopo_remoto), uma
    # vaga remota mundial de empresa sediada nos EUA passaria a ser barrada
    # pelo endereço da sede, que nunca foi o mercado real da vaga. Esse
    # flag existe pra distinguir os dois casos: `local` como mercado de
    # contratação de verdade (LinkedIn/Indeed, onde o campo reflete a
    # vaga) vs `local` como informação de sede (WeWorkRemotely, onde não
    # reflete). Mantém `local` preenchido pra exibir na notificação — só
    # tira ele da checagem de mercado.
    escopo_indefinido: bool = False
    # Score de pontuar_relevancia() (0-10), preenchido por filtrar_vagas()
    # depois que a vaga passa combina_com() — 0 até lá (nunca usado sozinho
    # pra decidir nada, só pra ORDENAR/destacar na notificação).
    relevancia: int = 0
    # Texto de motivo_aprovacao() (ver método), preenchido junto de
    # relevancia — "" até lá. Só pra aparecer na notificação; não
    # influencia filtro nem score.
    motivo: str = ""
    # Texto do anúncio (requisitos + responsabilidades), quando a fonte
    # permite buscar sem navegador — ver scrapers/descricao_*.py. Vazio nas
    # outras. Preenchido por filtrar_vagas ANTES do score, junto da
    # distância: é dele que saem os eixos de afinidade e barreira, e sem
    # ele o score só tinha o título pra ler — que em vaga de produto é
    # quase sempre "Product Owner" e nada mais.
    descricao: str = ""
    # Latitude/longitude da vaga, quando a fonte publica (hoje só o
    # InfoJobs, que põe no próprio card). Vale mais que qualquer
    # estimativa: as outras fontes obrigam a deduzir a posição de um CEP
    # ou do centro da cidade (ver utils/geo.py), com erro de 1 a 3 km.
    coordenadas: tuple[float, float] | None = None
    # Vaga sem cidade porque é programa nacional (ver
    # RegrasFiltro.aceitar_programa_nacional). Marcado pela FONTE, não
    # deduzido do texto: só o scraper sabe que está lendo um catálogo de
    # programa de trainee, e não um anúncio comum sem local preenchido.
    programa_nacional: bool = False
    # Data-limite de inscrição, em ISO (2026-09-17), quando a fonte
    # informa. Existe por causa de programa de trainee: diferente de vaga
    # comum, que fica aberta até preencher, trainee tem prazo fechado e
    # perder a data custa o ano inteiro. "" quando a fonte não diz.
    prazo_inscricao: str = ""
    # Distância em km até onde o usuário mora, pra vaga presencial/híbrida
    # (ver utils/geo.py). None = remota, ou endereço que não deu pra situar.
    # Preenchida por filtrar_vagas ANTES do score, porque descobrir o
    # endereço pode exigir rede (a fonte só dá a cidade no card de busca) e
    # pontuar_relevancia precisa continuar sendo função pura — é o que
    # mantém o score testável sem tocar em serviço nenhum.
    distancia_km: float | None = None

    def __post_init__(self):
        """Sobrepõe modalidade="Remoto" quando o TÍTULO contradiz (Híbrido/
        Presencial) — ver _modalidade_pelo_titulo.

        MEDIDO: essa correção existia só dentro de linkedin.py/
        linkedin_intl.py, aplicada manualmente na hora de montar o Job.
        indeed_intl.py tinha o mesmo problema (modalidade="Remoto" cravada
        direto quando o filtro nativo da URL está ligado, sem olhar o
        título) e não usava a correção — vaga híbrida do Indeed com filtro
        nativo passava como remota no perfil internacional. Import por
        scraper depende de cada um lembrar de aplicar; aqui roda pra TODO
        Job automaticamente, incluindo fonte futura que ainda nem existe.
        """
        modalidade_real = _modalidade_pelo_titulo(self.titulo)
        if modalidade_real and self.modalidade == "Remoto":
            self.modalidade = modalidade_real

    @property
    def id(self) -> str:
        """Identificador único da vaga, baseado no link (evita duplicatas).

        O hash usa o link sem query string (?utm_source=..., ?jobBoardSource=...
        etc.), porque alguns sites variam esses parâmetros entre visitas à
        mesma vaga — se entrassem no hash, a mesma vaga poderia gerar IDs
        diferentes em runs distintos e disparar notificação duplicada.
        """
        partes = urlsplit(self.link)
        # Exceção: fonte cujo link só identifica a vaga NA query. Sem isso,
        # "viewjob?jk=A" e "viewjob?jk=B" viram o mesmo id e só a primeira
        # vaga daquele endereço passa — o resto cai em ja_vista() pra
        # sempre. MEDIDO (dez/2026): cada domínio do Indeed Internacional
        # tinha exatamente 1 vaga salva desde ago/2026, e o BTG Pactual
        # (carreiras.btgpactual.com/vagas?gh_jid=...) só 1 desde que entrou.
        # Link sem esses parâmetros gera o mesmo id de antes.
        query = urlencode([
            (chave, valor) for chave, valor in parse_qsl(partes.query)
            if chave in _PARAMETROS_QUE_IDENTIFICAM
        ])
        link_normalizado = urlunsplit((partes.scheme, partes.netloc, partes.path, query, ""))
        return hashlib.md5(link_normalizado.encode()).hexdigest()

    @property
    def chave_secundaria(self) -> str:
        """Chave de dedup secundária: empresa + título normalizados.

        O `.id` sozinho é hash da URL — a mesma vaga publicada em fontes
        diferentes (ex: Gupy e LinkedIn, ou LinkedIn BR e LinkedIn Intl) tem
        URL diferente em cada uma, então o `.id` também diverge e a vaga
        passa como "nova" mais de uma vez. Medido: 23% de repetição (60
        registros pra 46 pares distintos). Empresa+título normalizados
        (minúsculo, sem acento) captura isso mesmo com pequena variação de
        formatação entre sites.
        """
        return f"{_normalizar(self.empresa)}|{_normalizar(self.titulo)}"

    @property
    def senioridade(self) -> str:
        """Nível classificado a partir do título (Júnior/Pleno/Sênior/...).

        Isso é só informativo pra notificação — a vaga não é excluída por
        senioridade em nenhum momento do filtro.
        """
        return _detectar_senioridade(self.titulo)

    @property
    def publicacao_antiga(self) -> bool:
        """True quando publicado_em bate um formato relativo em MESES ou
        ANOS (nunca dias/semanas) — ver _PADRAO_DATA_RELATIVA.

        MEDIDO: vaga real capturada no jobs.db (Solides, "ANALISTA DE
        DADOS / MIGRAÇÃO - PLENO") com publicado_em = "há 7 meses" —
        confirmado ao vivo que o Sólides ordena por "Data de postagem"
        (página 1 de "analista de dados" mostrando "há 1 dia" até "há 5
        dias" em sequência), então um resultado de meses só sobe pra
        página visível quando o TERMO de busca tem pouco volume — poucas
        vagas novas concorrendo, a antiga nunca é empurrada pra baixo.
        Mês inteiro sem a vaga sumir (nem o site atualizar a data) é sinal
        forte de vaga estagnada — pode já estar preenchida, ou a empresa
        esqueceu de tirar o anúncio do ar.

        Escopo deliberadamente limitado ao formato RELATIVO: "" (fonte não
        expõe data) e formato ABSOLUTO sem ano (ex: "Publicada em 11/08",
        ver _PADRAO_DATA_ABSOLUTA) sempre voltam False — não dá pra
        calcular idade de uma data absoluta sem saber o ano, então não
        arrisca falso positivo/negativo adivinhando. dia(s)/semana(s)
        também sempre False — só sinal INEQUÍVOCO de "há muito tempo"
        conta, não estimativa por ausência de dado.
        """
        texto = _normalizar(self.publicado_em)
        return "mes" in texto or "ano" in texto

    @property
    def escopo_remoto(self) -> set[str]:
        """Mercado(s) geográfico(s) da vaga remota ({"Estados Unidos"},
        {"Brasil", "LATAM"}...), derivado do texto de `local` — ver
        extrair_escopo_remoto(). Conjunto VAZIO quando o texto não declara
        restrição nenhuma (remoto "puro", ou vaga que nem é remota). Um
        texto pode declarar mais de um mercado ao mesmo tempo ("Remote -
        LATAM + Brazil") — devolve todos, não só o primeiro que bater. Só
        informativo por si só; combina_com() é quem decide se rejeita com
        base em RegrasFiltro.mercados_remoto_aceitos.

        `escopo_indefinido=True` (ver campo acima) força conjunto vazio
        direto, sem nem chamar extrair_escopo_remoto — usado quando
        `local` não representa mercado de contratação (ex: sede da empresa
        no WeWorkRemotely), então não tem base nenhuma pra derivar escopo
        dali, mesmo com modalidade="Remoto".

        Passa `self.modalidade` junto: fonte com filtro nativo (LinkedIn
        f_WT=2) confirma remoto por esse campo, não mais escrevendo
        "Remoto" dentro de `local` — sem isso, extrair_escopo_remoto nunca
        achava o separador "remot..." no texto e devolvia conjunto vazio
        (sem restrição) pra vaga remota confirmada, mesmo vinda dos
        EUA/Índia/etc.
        """
        if self.escopo_indefinido:
            return set()
        return extrair_escopo_remoto(self.local, self.modalidade)

    def combina_com(self, regras: RegrasFiltro) -> bool:
        """Verifica se a vaga bate com pelo menos uma keyword E uma cidade/modalidade.

        Cargo e localização são checados em campos separados (título e local,
        respectivamente) — antes eram concatenados num texto só, o que causava
        falso positivo: vaga americana com "Hybrid Remote" no TÍTULO batia
        com "remot" e passava como se fosse remota no Brasil, mesmo com
        local="Bloomington, IN". Cada critério agora só pode bater no campo
        que realmente representa.

        Título e local também são normalizados (minúsculo, sem acento) antes
        de comparar, assim como as keywords/cidades — evita falha de match
        por site escrever "Maceio" sem acento, ou por qualquer inconsistência
        de acentuação entre o texto do site e o que está no config.py.

        Cargo tem duas regras diferentes:
        - keywords_forte: título que já é inequívoco do escopo (ex: "Product
          Owner"), basta bater no título.
        - keywords_ambiguo: também é usado em vaga de outra área (ex:
          "Trainee" existe em banco/varejo/jurídico, "Business Analyst"
          existe em RH e finanças) — só conta se o título TAMBÉM tiver um dos
          qualificadores de domínio (ex: "produto", "tecnologia", "dados").
          É o que permite ir adicionando cargo adjacente sem cada um virar
          fonte de ruído sozinho.
        """
        return self._avaliar(regras).aprovada

    def _avaliar(self, regras: RegrasFiltro) -> _Avaliacao:
        """Faz a conta completa uma vez só — combina_com() e
        pontuar_relevancia() leem o mesmo resultado, em vez de cada um
        recalcular por conta própria (ver MEDIDO em _Avaliacao)."""
        titulo_norm = _sem_marcador_de_genero(_normalizar(self.titulo))
        local_norm = _normalizar(self.local)
        modalidade_norm = _normalizar(self.modalidade)

        bate_forte = (
            any(_contem_termo(_normalizar(k), titulo_norm) for k in regras.keywords_forte)
            or (
                any(_contem_termo(_normalizar(k), titulo_norm) for k in regras.keywords_com_nivel or [])
                and self.senioridade in (regras.niveis_que_confirmam_cargo or [])
            )
            or (
                any(_contem_termo(_normalizar(k), titulo_norm) for k in regras.keywords_com_ia or [])
                and any(_contem_termo(_normalizar(t), titulo_norm) for t in regras.termos_ia or [])
            )
        )

        bate_ambiguo = any(
            _normalizar(k) in titulo_norm for k in regras.keywords_ambiguo
        ) and any(
            _contem_termo(_normalizar(q), titulo_norm, aceitar_plural=True)
            for q in regras.qualificadores_dominio
        )

        # Espelho da regra acima: ferramenta no título só vale com cargo junto.
        bate_ferramenta = any(
            _normalizar(f) in titulo_norm for f in regras.ferramentas_titulo
        ) and any(
            _contem_termo(_normalizar(q), titulo_norm, aceitar_plural=True)
            for q in regras.qualificadores_cargo
        )

        bate_trainee_tech = self._bate_trainee_tech(regras, titulo_norm)

        bate_keyword = bate_forte or bate_ambiguo or bate_ferramenta or bate_trainee_tech

        # Antes: _e_remoto(local_norm), redetectando por substring dentro de
        # `local` toda vez que combina_com() rodava (inclusive mais de uma
        # vez pra mesma vaga, no pipeline internacional). Agora o scraper
        # já classifica a modalidade uma vez, na extração, e aqui só se lê o
        # campo — sem reparsear texto.
        #
        # "remote" (inglês) entra aqui também: CIDADES_INTL usa ["Remote",
        # "Remoto"] pras duas grafias. Sem incluir "remote" nesse conjunto,
        # ele caía no branch de cidade normal abaixo (bate_cidade por
        # substring cru em local_norm) — que sempre batia, porque o texto de
        # local de vaga remota internacional quase sempre contém a palavra
        # "remote" literalmente. Isso ignorava completamente o campo
        # modalidade E o filtro de mercado (escopo) logo abaixo: bastava o
        # texto conter "remote" que passava, mesmo pra vaga só remota nos
        # EUA. Tratando "remote" como flag de remoto (igual "remoto"), ele
        # passa pelo mesmo caminho de bate_remoto/escopo que "remoto" já
        # passava, em vez de furar o filtro por um atalho.
        _FLAGS_REMOTO = ("remoto", "remota", "remote")
        quer_remoto = any(_normalizar(c) in _FLAGS_REMOTO for c in regras.cidades)
        bate_remoto = quer_remoto and modalidade_norm in ("remoto", "remota")

        # Calculado uma vez só e reaproveitado nos dois gates abaixo
        # (mercado aceito e idioma exigido) — os dois leem o mesmo escopo.
        escopos = self.escopo_remoto if bate_remoto else set()

        # MEDIDO: "Remote — US only", "Remote — India", "Remote — Portugal" e
        # "Remote — Brazil only" passavam todos igual, porque até aqui só
        # importava SE era remoto, nunca PRA QUEM. Quando a config define
        # mercados_remoto_aceitos, uma vaga remota com escopo geográfico
        # explícito no texto só bate se PELO MENOS UM dos mercados
        # declarados estiver na lista aceita — vaga remota SEM escopo
        # declarado (texto não diz "US only" nem nada parecido) continua
        # batendo normalmente, porque não tem base nenhuma pra rejeitar.
        # None (default) mantém o comportamento de antes: aceita qualquer
        # remoto, sem checar mercado.
        #
        # MEDIDO: "Remote - Brazil/LATAM" e "Remote - LATAM + Brazil"
        # declaram DOIS mercados no mesmo texto — comparar só um valor
        # (o que a extração antiga devolvia) descartava a vaga sempre que o
        # valor sobrevivente não era o aceito, mesmo quando o outro mercado
        # declarado era. Interseção de conjuntos em vez de igualdade de
        # string: aprova se qualquer mercado declarado bater.
        if bate_remoto and regras.mercados_remoto_aceitos is not None:
            if escopos:
                mercados_aceitos_norm = {_normalizar(m) for m in regras.mercados_remoto_aceitos}
                escopos_norm = {_normalizar(e) for e in escopos}
                if not (escopos_norm & mercados_aceitos_norm):
                    bate_remoto = False

        # MEDIDO: "Senior Data Analyst"/"Data Analyst" remoto, sem mercado
        # declarado, passava sem nenhuma relação com espanhol/português —
        # a exigência de idioma vivia só no termo de busca, nunca era
        # reconferida aqui. Análogo a keywords_ambiguo: escopo que já é
        # país hispanofalante/lusófono aceito É o sinal de idioma (não
        # passa por aqui de novo — se bate_remoto sobreviveu ao gate
        # acima com escopos não-vazio, é porque já bateu um mercado
        # aceito). Só entra em jogo quando escopos está vazio (remoto sem
        # mercado declarado nenhum) — aí exige idioma/mercado no título.
        idioma_bateu_titulo = regras.idiomas_exigidos is not None and any(
            _contem_termo(_normalizar(i), titulo_norm) for i in regras.idiomas_exigidos
        )

        if bate_remoto and regras.idiomas_exigidos is not None and not escopos:
            if not idioma_bateu_titulo:
                bate_remoto = False

        bate_cidade = (
            bate_remoto
            or (regras.aceitar_programa_nacional and self.programa_nacional)
            or any(
                _contem_termo(_normalizar(c), local_norm)
                for c in regras.cidades
                if _normalizar(c) not in _FLAGS_REMOTO
            )
        )

        # Blocklist: única regra que REJEITA por presença, não por ausência
        # (ver RegrasFiltro.termos_excluidos).
        excluida = regras.termos_excluidos is not None and any(
            _contem_termo(_normalizar(t), titulo_norm) for t in regras.termos_excluidos
        )
        if regras.niveis_excluidos and self.senioridade in regras.niveis_excluidos:
            excluida = True

        return _Avaliacao(
            aprovada=bate_keyword and bate_cidade and not excluida,
            bate_forte=bate_forte,
            bate_ambiguo=bate_ambiguo,
            bate_ferramenta=bate_ferramenta,
            bate_trainee_tech=bate_trainee_tech,
            bate_remoto=bate_remoto,
            escopos=escopos,
            mercado_confirmado=bate_remoto and bool(escopos),
            idioma_bateu_titulo=idioma_bateu_titulo,
        )

    def _bate_trainee_tech(self, regras: RegrasFiltro, titulo_norm: str) -> bool:
        """Trainee que interessa: de tecnologia/IA/produto (ver
        QUALIFICADORES_TRAINEE) ou de uma empresa-alvo (ver
        EMPRESAS_TRAINEE).

        Em programa nacional (Seja Trainee) o link entra junto: o título é
        manchete sobre a empresa e o slug costuma trazer o nome do programa
        ("/trainee-next-ai-grupo-olx-vagas-abertas/")."""
        if not (regras.qualificadores_trainee or regras.empresas_trainee):
            return False
        if not _contem_termo("trainee", titulo_norm, aceitar_plural=True):
            return False

        texto = titulo_norm
        if self.programa_nacional:
            slug = urlsplit(self.link).path.replace("-", " ").replace("/", " ")
            texto = f"{titulo_norm} {_normalizar(slug)}"

        if any(
            _contem_termo(_normalizar(t), texto)
            for t in (regras.termos_excluidos_trainee or [])
        ):
            return False
        if any(
            _contem_termo(_normalizar(q), texto, aceitar_plural=True)
            for q in (regras.qualificadores_trainee or [])
        ):
            return True
        texto_empresa = f"{texto} {_normalizar(self.empresa)}"
        return any(
            _contem_termo(_normalizar(e), texto_empresa)
            for e in (regras.empresas_trainee or [])
        )

    @property
    def prazo_encerrado(self) -> bool:
        """True quando a data-limite de inscrição já passou. NÃO filtra e
        NÃO desconta no score: a data é extraída de texto corrido no caso
        dos programas de trainee (ver scrapers/sejatrainee.py), e um
        engano na extração não pode custar a vaga. Serve pra avisar na
        notificação — quem decide é quem lê."""
        if not self.prazo_inscricao:
            return False
        try:
            return date.fromisoformat(self.prazo_inscricao) < date.today()
        except ValueError:
            return False

    def afinidade(self) -> tuple[int, list[str]]:
        """Quantos dos diferenciais do usuário a vaga pede (0 a 3), e
        quais — o segundo valor entra na notificação, pra ele ver POR QUE
        a vaga pontuou alto.

        Lê título + descrição. Sem descrição (fonte que não expõe, ver
        scrapers/descricao_*.py), sobra o título e o resultado tende a 0 —
        é a limitação conhecida do eixo, não um julgamento sobre a vaga.
        """
        texto = _normalizar(f"{self.titulo}\n{self.descricao}")
        grupos = [
            nome for nome, termos in _GRUPOS_AFINIDADE.items()
            if any(_contem_termo(t, texto, aceitar_plural=True) for t in termos)
        ]
        return min(len(grupos), _TETO_AFINIDADE), grupos

    def encaixe(self) -> tuple[list[str], list[str]]:
        """O que a vaga pede que o usuário tem, e o que falta (ver
        REQUISITOS_QUE_TEM e LACUNAS_CURRICULO em config.py).

        Só lê a descrição: sem ela, as duas listas vêm vazias e a
        notificação omite a linha — não dá pra afirmar encaixe pelo título.
        Não pontua nada; afinidade() e barreira() é que mexem na nota.
        """
        if not self.descricao:
            return [], []
        texto = _normalizar(self.descricao)

        def _presentes(grupos: dict[str, list[str]]) -> list[str]:
            return [
                rotulo for rotulo, termos in grupos.items()
                if any(_contem_termo(_normalizar(t), texto) for t in termos)
            ]

        falta = _presentes(LACUNAS_CURRICULO)
        if _PADRAO_ANOS_ALTOS.search(texto):
            falta.append("5+ anos de experiência")
        return _presentes(REQUISITOS_QUE_TEM), falta

    def barreira(self, regras: RegrasFiltro | None = None) -> tuple[int, list[str]]:
        """Desconto por requisito que o usuário não atende, e quais.

        Anos e certificação só existem na descrição (título nunca diz
        "exigimos 5 anos"). O setor restrito é o único que também olha
        EMPRESA e TÍTULO: a proptech raramente se descreve como
        "imobiliária" no corpo do anúncio — quem entrega o sinal é o nome
        da empresa.
        """
        texto = _normalizar(self.descricao)
        pontos = 0
        motivos = []

        if _PADRAO_ANOS_ALTOS.search(texto):
            pontos += _PESO_ANOS_ALTOS
            motivos.append("pede 5+ anos")

        if any(_contem_termo(t, texto) for t in _TERMOS_CERTIFICACAO):
            pontos += _PESO_CERTIFICACAO
            motivos.append("pede certificação")

        if regras is not None and self._e_setor_restrito(regras):
            pontos += _PESO_SETOR_RESTRITO
            motivos.append("setor restrito por contrato")

        return pontos, motivos

    def _e_setor_restrito(self, regras: RegrasFiltro) -> bool:
        empresa_norm = _normalizar(self.empresa)
        if any(_normalizar(e) in empresa_norm for e in (regras.empresas_setor_restrito or [])):
            return True

        # Termo de setor procurado em título + empresa + descrição: o
        # anúncio pode se identificar em qualquer um dos três ("Product
        # Owner - Locação", "Imobiliária X", "plataforma de imóveis").
        texto = _normalizar(f"{self.titulo}\n{self.empresa}\n{self.descricao}")
        return any(_contem_termo(_normalizar(t), texto, aceitar_plural=True)
                   for t in (regras.setores_restritos or []))

    def pontuar_relevancia(self, regras: RegrasFiltro) -> int:
        """Score de 0 a 10 pra ORDENAR vagas que já passaram combina_com()
        — não filtra nada, não muda quantas vagas notificam. Soma simples
        de pontos por sinal, sem aprendizado de máquina (conjunto pequeno,
        conhecido — não precisa de modelo).

        - Cargo no título: 3 se bateu keyword forte, 2 se bateu só o par
          ambíguo+qualificador, 0 se só bateu por ferramenta.
        - Senioridade: Trainee/Júnior/Pleno (prioridade do usuário) = +2;
          título sem nível classificável = +1 (não penaliza por falta de
          informação); Sênior/Especialista/Liderança = -2; Estágio = 0.
        - Local: 2 pra presencial/híbrida dentro do raio confortável ou
          remota com mercado aceito confirmado; 1 entre o raio e 20 km, ou
          remota sem mercado declarado; 0 além de 20 km.
        - Afinidade com o currículo: 0 a 3 (ver afinidade()).
        - Barreira: soma dos impedimentos (ver barreira()) — 5+ anos de
          experiência (-2), certificação exigida (-1) e setor proibido por
          contrato (-3). Pode passar de -3 quando se acumulam; o resultado
          final é travado em 0.

        MEDIDO — por que a escala mudou: até aqui o score só lia o TÍTULO,
        e título de vaga de produto não carrega quase nada ("Product Owner"
        e ponto). O resultado era cargo forte (3) + mercado (2) + nível não
        declarado (1) = 6 em quase tudo, com o 10 inalcançável por
        construção: dependia de eixos que praticamente nunca disparavam
        (ferramenta no título, idioma). Os dois eixos novos leem a
        DESCRIÇÃO, que é onde a vaga realmente se diferencia — e o teto
        virou alcançável: 3 + 2 + 2 + 3 = 10.
        """
        av = self._avaliar(regras)

        # Trainee de tech conta como cargo forte: o filtro já exigiu o
        # domínio certo, e é o tipo de vaga que o usuário mais quer — com
        # peso de ambíguo cairia de 7 pra 6 e iria só pro digest.
        if av.bate_forte or av.bate_trainee_tech:
            pontos_cargo = _PESO_CARGO_FORTE
        elif av.bate_ambiguo:
            pontos_cargo = _PESO_CARGO_AMBIGUO
        else:
            pontos_cargo = 0

        nivel = self.senioridade
        if nivel in _NIVEIS_SENIORIDADE_ALVO:
            pontos_senioridade = _PESO_SENIORIDADE_ALVO
        elif nivel in _NIVEIS_SENIORIDADE_ACIMA_DO_ALVO:
            pontos_senioridade = _PESO_SENIORIDADE_ACIMA_DO_ALVO
        elif nivel == "Não especificado" or nivel.startswith("Nível "):
            pontos_senioridade = _PESO_SENIORIDADE_NEUTRA
        else:
            pontos_senioridade = 0  # Estágio — nem alvo nem acima, neutro-baixo

        # Local: mercado e deslocamento no mesmo eixo. Distância só existe
        # pra vaga presencial/híbrida; quando existe, é ela que manda.
        if self.distancia_km is not None:
            if self.distancia_km <= RAIO_IDEAL_KM:
                pontos_local = _PESO_MERCADO
            elif self.distancia_km <= _LIMITE_DISTANCIA_LONGE_KM:
                pontos_local = _PESO_MERCADO_NAO_CONFIRMADO
            else:
                pontos_local = 0
        elif not av.bate_remoto or av.mercado_confirmado:
            pontos_local = _PESO_MERCADO
        else:
            pontos_local = _PESO_MERCADO_NAO_CONFIRMADO

        pontos_afinidade, _ = self.afinidade()
        pontos_barreira, _ = self.barreira(regras)

        total = (
            pontos_cargo + pontos_senioridade + pontos_local
            + pontos_afinidade + pontos_barreira
        )
        # Trava na faixa 0-10: a barreira pode empurrar pra negativo, e
        # score negativo não significa nada pra quem lê a notificação.
        return max(0, min(10, total))

    def motivo_aprovacao(self, regras: RegrasFiltro) -> str:
        """Qual sinal aprovou a vaga — só pra aparecer na notificação, não
        influencia combina_com() nem pontuar_relevancia(). MEDIDO: a
        mensagem nunca dizia qual regra bateu; via o resultado (vaga
        chegou), nunca a causa (por que ela passou) — sem isso não dá pra
        perceber, olhando as notificações, que uma keyword_ambiguo ou uma
        ferramenta específica está trazendo lixo (teria que ir direto no
        código/log pra descobrir).

        Sinal de cargo (sempre um dos três — bate_keyword exige pelo menos
        um pra aprovar), mesma prioridade de pontuar_relevancia:
        - "Cargo forte": bateu keyword inequívoca do escopo (ex: "Product
          Owner").
        - "Cargo ambíguo + qualificador": cargo genérico (ex: "Trainee",
          "Business Analyst") só aprovado por causa do qualificador de
          domínio junto.
        - "Ferramenta + cargo": aprovou por ferramenta/método no título (ex:
          "Scrum"), não por palavra de cargo.

        Mais " · idioma sem mercado" quando a vaga é remota, o texto não
        declarou mercado nenhum, e só passou no gate de geografia porque o
        idioma apareceu no título — o caminho mais frágil dos três (ver
        MEDIDO no item 03: foi exatamente esse caminho que deixava passar
        vaga sem relação nenhuma com o mercado antes da correção)."""
        av = self._avaliar(regras)
        if av.bate_forte:
            motivo = "Cargo forte"
        elif av.bate_trainee_tech:
            motivo = "Trainee de tecnologia/IA ou empresa-alvo"
        elif av.bate_ambiguo:
            motivo = "Cargo ambíguo + qualificador"
        else:
            motivo = "Ferramenta + cargo"
        if av.bate_remoto and not av.escopos and av.idioma_bateu_titulo:
            motivo += " · idioma sem mercado"
        return motivo

    def escopo_rejeitado_por_mercado(self, regras: RegrasFiltro) -> set[str] | None:
        """Só pra diagnóstico/log (ver utils/filtro.py) — refaz o mesmo
        cálculo do gate de mercado que combina_com() usa, sem decidir nada
        sozinho (não influencia se a vaga passa ou não). Devolve o conjunto
        de escopos declarados quando ELE é o motivo da vaga não bater
        (remota, mercado declarado no texto, nenhum mercado declarado está
        na lista aceita) — None quando não se aplica: não é remota, não
        declarou mercado nenhum, ou o mercado bateu.

        MEDIDO: sem visibilidade de QUAL escopo derrubou a vaga, um país
        mal reconhecido (texto cru tipo "lagos nigeria", não mapeado em
        _MERCADOS_REMOTO) só aparece pro funil como "menos uma filtrada" —
        indistinguível de qualquer outro descarte. Foi assim que o bug do
        item 01 (escopo virando allowlist) passou despercebido até virar
        relato explícito.
        """
        if regras.mercados_remoto_aceitos is None:
            return None
        modalidade_norm = _normalizar(self.modalidade)
        _FLAGS_REMOTO = ("remoto", "remota", "remote")
        quer_remoto = any(_normalizar(c) in _FLAGS_REMOTO for c in regras.cidades)
        if not (quer_remoto and modalidade_norm in ("remoto", "remota")):
            return None
        escopos = self.escopo_remoto
        if not escopos:
            return None
        mercados_aceitos_norm = {_normalizar(m) for m in regras.mercados_remoto_aceitos}
        escopos_norm = {_normalizar(e) for e in escopos}
        if escopos_norm & mercados_aceitos_norm:
            return None
        return escopos