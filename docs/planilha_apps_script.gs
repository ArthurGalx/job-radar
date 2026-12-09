/**
 * JobRadar -> Google Sheets
 *
 * Cole este arquivo em Extensões > Apps Script, DENTRO da planilha que vai
 * receber as vagas, e publique como web app (Implantar > Nova implantação >
 * Tipo: App da Web; Executar como: Eu; Quem pode acessar: Qualquer pessoa).
 * A URL /exec gerada vira o secret SHEETS_WEBHOOK_URL do repositório.
 *
 * "Qualquer pessoa" é exigência do Google pra que um POST sem login do
 * Google funcione — é o que permite o GitHub Actions escrever aqui sem
 * service account. Por isso a URL sozinha NÃO basta: todo POST precisa
 * trazer o mesmo TOKEN definido abaixo, que também vira secret
 * (SHEETS_TOKEN). Sem isso, quem descobrisse a URL escreveria na planilha.
 *
 * Contrato do POST (montado em exporters/sheets.py):
 *   { "token": "...", "colunas": ["encontrada_em", ...], "linha": {...} }
 * A ordem das colunas vem no próprio payload de propósito: acrescentar um
 * campo novo no Python não obriga a mexer e republicar este script.
 *
 * ACOMPANHAMENTO (colunas suas, o robô nunca escreve nelas):
 *   - etapa: lista fixa (inscrito, teste, entrevista, recusado, aprovado),
 *     pra dar pra contar em que etapa a candidatura mais trava.
 *   - data_inscricao: preenchida sozinha com a data de hoje quando a etapa
 *     vira "inscrito" (ver onEdit), e editável à mão.
 *
 * LISTA DO DIA (dez/2026): os botões "Me inscrevi" e "Pular" do Telegram
 * mandam { "token", "acao": "atualizar", "link", "valores" } e este script
 * preenche a linha da vaga (etapa, data_inscricao, "Fiz inscrição?" ou
 * "Não gostei"). Depois de colar a versão nova, publique de novo:
 * Implantar > Gerenciar implantações > lápis > Versão: Nova versão >
 * Implantar. Assim a URL continua a mesma e o secret não muda.
 *
 *
 * ALERTAS DO GMAIL (dez/2026): o radar também pede { "token", "acao":
 * "emails" } e recebe os alertas de vaga do LinkedIn e do Glassdoor das
 * últimas 24h (ver _emailsDeVagas).
 *
 * AGENDA (dez/2026): { "token", "acao": "agenda" } devolve só o início e o
 * fim dos seus horários "Inscrições em vagas" no Google Agenda (ver
 * _sessoesDeInscricao). O radar manda a lista de vagas umas 3h antes.
 *
 * ARQUIVO (dez/2026): { "token", "acao": "arquivar" } move pra aba
 * "Arquivo" as vagas velhas ou já decididas (ver _vaiProArquivo). Nada é
 * apagado. O radar pede isso junto com cada lista.
 *
 * Depois de colar esta versão:
 *   1. selecione a função autorizar e clique em Executar — o Google pede
 *      permissão pra ler o Gmail e a Agenda; aceite;
 *   2. selecione a função enxugarPlanilha e clique em Executar (uma vez
 *      só): arquiva o que é velho e esconde as colunas que só o robô usa;
 *   3. publique de novo (mesmo passo a passo de cima: Nova versão).
 *
 * Pra criar as duas e limpar o "Fit Cultural" que veio preenchido na
 * coluna "Fazer prova": no editor do Apps Script, escolha a função
 * configurarAcompanhamento e clique em Executar (uma vez só). Linhas novas
 * que o robô cria já nascem com a lista de etapas e com "Fazer prova" vazia.
 */

// TROQUE por um valor secreto seu (qualquer string longa e aleatória) e
// use exatamente o mesmo no secret SHEETS_TOKEN do GitHub.
var TOKEN = 'COLE_AQUI_UM_SEGREDO_LONGO';

// Aba que recebe as vagas. Precisa existir na planilha.
var ABA = 'Página1';

var COLUNA_ETAPA = 'etapa';
var COLUNA_DATA_INSCRICAO = 'data_inscricao';
var ETAPAS = ['inscrito', 'teste', 'entrevista', 'recusado', 'aprovado'];

// Coluna sua que veio preenchida com "Fit Cultural" em ~380 linhas. O robô
// não escreve nela (manda vazio em toda coluna que não é dele); o valor
// veio de preenchimento na própria planilha. configurarAcompanhamento()
// limpa o que já existe; doPost garante vazio nas linhas novas.
var COLUNA_FAZER_PROVA = 'Fazer prova';
var VALOR_PADRAO_FAZER_PROVA = 'Fit Cultural';

// Coluna do robô que você renomeou na planilha: o robô manda "link", a
// planilha chama "Link". Coluna nova é criada com o nome daqui.
var APELIDOS = {
  prazo_inscricao: 'Fim da inscrição',
  link: 'Link',
  descricao: 'Requisitos',
  lacunas: 'Falta'
};

// Campo que o robô mandava e saiu da planilha (dez/2026). Enquanto a
// versão nova do robô não está no ar, ele ainda chega: ignora, em vez de
// criar coluna.
var CAMPOS_IGNORADOS = ['tem'];

function _colunaDaPlanilha(indices, nome) {
  var i = _indiceSemCaixa(indices, nome);
  if (i === undefined && APELIDOS[nome]) i = _indiceSemCaixa(indices, APELIDOS[nome]);
  return i;
}

function doPost(e) {
  var lock = LockService.getScriptLock();
  // Dois ciclos do radar (perfil Brasil e Internacional) podem escrever ao
  // mesmo tempo. Sem lock, duas requisições leem o mesmo getLastRow() e uma
  // sobrescreve a linha da outra.
  lock.waitLock(30000);

  try {
    var corpo = JSON.parse(e.postData.contents);

    if (!corpo.token || corpo.token !== TOKEN) {
      return _resposta({ ok: false, erro: 'token inválido' });
    }

    var planilha = SpreadsheetApp.getActiveSpreadsheet();
    var aba = planilha.getSheetByName(ABA) || planilha.getSheets()[0];

    // Fonte "e-mail" do radar: devolve os alertas de vaga do Gmail.
    if (corpo.acao === 'emails') {
      return _resposta(_emailsDeVagas());
    }

    // Horários de inscrição da agenda: quando a lista de vagas sai.
    if (corpo.acao === 'agenda') {
      return _resposta(_sessoesDeInscricao());
    }

    // Aba principal enxuta: vaga velha ou decidida vai pra aba Arquivo.
    if (corpo.acao === 'arquivar') {
      return _resposta(_arquivar(planilha, aba));
    }

    // Botões da lista do dia no Telegram ("Me inscrevi"/"Pular"): atualiza
    // a linha existente em vez de criar uma nova.
    if (corpo.acao === 'atualizar') {
      return _resposta(_atualizarLinha(aba, corpo.link, corpo.valores || {}));
    }

    // "extras": campos que a versão antiga deste script (que gravava por
    // posição) não pode receber — caíam nas suas caixinhas.
    var colunas = corpo.colunas.concat(corpo.extras || []).filter(function (nome) {
      return CAMPOS_IGNORADOS.indexOf(nome) === -1;
    });
    var linha = corpo.linha;

    // Cabeçalho só na primeira escrita — depois disso a planilha é sua:
    // renomear coluna, congelar linha, colorir, o que for.
    if (aba.getLastRow() === 0) {
      aba.appendRow(colunas);
      aba.getRange(1, 1, 1, colunas.length).setFontWeight('bold');
      aba.setFrozenRows(1);
    }

    // Escrita por NOME de coluna, não por posição. A versão anterior
    // montava o array na ordem de `colunas` e dava appendRow — o que
    // funciona só enquanto a planilha for exatamente as colunas do robô.
    // Assim que o usuário acrescenta coluna própria ("Fiz inscrição?",
    // "Respondeu?"), qualquer campo NOVO vindo do Python passaria a cair
    // em cima da coluna dele. Lendo o cabeçalho e casando por nome, coluna
    // manual fica intocada, ordem pode ser trocada na mão, e campo novo é
    // criado no fim em vez de sobrescrever o que já existe.
    var indicePorNome = _indicesPorNome(aba);

    // Onde cada campo do robô vai: mesma coluna sem diferenciar maiúscula,
    // ou a que você renomeou (APELIDOS). Sem nenhuma das duas: cria no fim.
    var destino = {};
    for (var n = 0; n < colunas.length; n++) {
      var i = _colunaDaPlanilha(indicePorNome, colunas[n]);
      if (i === undefined) {
        var nome = APELIDOS[colunas[n]] || colunas[n];
        var nova = aba.getLastColumn() + 1;
        aba.getRange(1, nova).setValue(nome).setFontWeight('bold');
        indicePorNome[nome] = nova - 1;
        i = nova - 1;
      }
      destino[colunas[n]] = i;
    }

    // Dedup por link: o banco do radar já evita reprocessar a mesma vaga,
    // mas o jobs.db pode ser restaurado de um commit antigo (o workflow
    // versiona o banco e faz rebase em caso de push concorrente) e aí a
    // mesma vaga voltaria a ser "nova". A planilha é a cópia que você
    // anota à mão — duplicar linha aqui custa mais caro do que uma
    // varredura de coluna a cada POST.
    var indiceLink = destino.link;
    if (indiceLink !== undefined && aba.getLastRow() > 1) {
      var links = aba.getRange(2, indiceLink + 1, aba.getLastRow() - 1, 1).getValues();
      for (var i = 0; i < links.length; i++) {
        if (links[i][0] === linha.link) {
          return _resposta({ ok: true, duplicada: true });
        }
      }
    }

    // Monta a linha do tamanho do cabeçalho ATUAL, deixando em branco toda
    // coluna que não veio no payload — inclusive as suas, que continuam
    // com o valor/checkbox que já tinham nas linhas anteriores e nascem
    // vazias nas novas.
    var largura = Math.max(aba.getLastColumn(), colunas.length);
    var valores = new Array(largura).fill('');
    for (var j = 0; j < colunas.length; j++) {
      var valor = linha[colunas[j]];
      valores[destino[colunas[j]]] = (valor === undefined || valor === null) ? '' : valor;
    }
    aba.appendRow(valores);
    _prepararLinhaNova(aba, aba.getLastRow(), indicePorNome);
    _estenderCores(aba, aba.getLastRow());

    return _resposta({ ok: true });
  } catch (erro) {
    return _resposta({ ok: false, erro: String(erro) });
  } finally {
    lock.releaseLock();
  }
}

function _resposta(objeto) {
  return ContentService
    .createTextOutput(JSON.stringify(objeto))
    .setMimeType(ContentService.MimeType.JSON);
}


// ---------------------------------------------------------------------------
// Acompanhamento da candidatura
// ---------------------------------------------------------------------------

function _aba() {
  var planilha = SpreadsheetApp.getActiveSpreadsheet();
  return planilha.getSheetByName(ABA) || planilha.getSheets()[0];
}

function _indicesPorNome(aba) {
  var cabecalho = aba.getRange(1, 1, 1, aba.getLastColumn()).getValues()[0];
  var indices = {};
  for (var c = 0; c < cabecalho.length; c++) {
    indices[String(cabecalho[c]).trim()] = c;
  }
  return indices;
}

// Cria a coluna no fim se ainda não existir; devolve o número (1-based).
function _garantirColuna(aba, nome) {
  var indices = _indicesPorNome(aba);
  if (nome in indices) return indices[nome] + 1;
  var nova = aba.getLastColumn() + 1;
  aba.getRange(1, nova).setValue(nome).setFontWeight('bold');
  return nova;
}

function _regraEtapa() {
  return SpreadsheetApp.newDataValidation()
    .requireValueInList(ETAPAS, true)
    .setAllowInvalid(false)
    .build();
}

function _regraData() {
  return SpreadsheetApp.newDataValidation()
    .requireDate()
    .setAllowInvalid(false)
    .build();
}

// Linha recém-criada pelo robô: lista de etapas e validação de data (a
// validação aplicada na coluna inteira não alcança linha acrescentada
// depois), e "Fazer prova" vazia.
function _prepararLinhaNova(aba, numeroLinha, indicePorNome) {
  if (COLUNA_ETAPA in indicePorNome) {
    aba.getRange(numeroLinha, indicePorNome[COLUNA_ETAPA] + 1).setDataValidation(_regraEtapa());
  }
  if (COLUNA_DATA_INSCRICAO in indicePorNome) {
    aba.getRange(numeroLinha, indicePorNome[COLUNA_DATA_INSCRICAO] + 1)
      .setDataValidation(_regraData())
      .setNumberFormat('dd/mm/yyyy');
  }
  if (COLUNA_FAZER_PROVA in indicePorNome) {
    aba.getRange(numeroLinha, indicePorNome[COLUNA_FAZER_PROVA] + 1).clearContent();
  }
}

// As cores da planilha (nota, modalidade, prazo, inscrição) são regras de
// formatação condicional, e regra não cresce sozinha com linha acrescentada
// no fim. Regra que terminava na linha de cima passa a incluir a nova.
function _estenderCores(aba, numeroLinha) {
  var regras = aba.getConditionalFormatRules();
  var mudou = false;
  var novas = regras.map(function (regra) {
    var faixas = regra.getRanges();
    var estendidas = faixas.map(function (f) {
      if (f.getLastRow() !== numeroLinha - 1) return f;
      mudou = true;
      return aba.getRange(f.getRow(), f.getColumn(), numeroLinha - f.getRow() + 1, f.getNumColumns());
    });
    return estendidas === faixas ? regra : regra.copy().setRanges(estendidas).build();
  });
  if (mudou) aba.setConditionalFormatRules(novas);
}

// Rode UMA vez pelo editor (Executar > configurarAcompanhamento).
function configurarAcompanhamento() {
  var aba = _aba();
  var colEtapa = _garantirColuna(aba, COLUNA_ETAPA);
  var colData = _garantirColuna(aba, COLUNA_DATA_INSCRICAO);

  var linhas = aba.getLastRow() - 1;
  if (linhas > 0) {
    aba.getRange(2, colEtapa, linhas, 1).setDataValidation(_regraEtapa());
    aba.getRange(2, colData, linhas, 1).setDataValidation(_regraData()).setNumberFormat('dd/mm/yyyy');
  }

  var limpas = _limparPadraoFazerProva(aba);
  SpreadsheetApp.getActiveSpreadsheet().toast(
    'Colunas etapa e data_inscricao prontas. "' + VALOR_PADRAO_FAZER_PROVA +
    '" apagado de ' + limpas + ' linha(s) em "' + COLUNA_FAZER_PROVA + '".'
  );
}

// Apaga o "Fit Cultural" padrão. Preserva a linha em que você já marcou
// inscrição (coluna "Fiz inscrição?" marcada, ou etapa preenchida): ali o
// valor pode ter sido escolhido de propósito.
function _limparPadraoFazerProva(aba) {
  var indices = _indicesPorNome(aba);
  if (!(COLUNA_FAZER_PROVA in indices) || aba.getLastRow() < 2) return 0;

  var dados = aba.getRange(2, 1, aba.getLastRow() - 1, aba.getLastColumn()).getValues();
  var iProva = indices[COLUNA_FAZER_PROVA];
  var iInscricao = indices['Fiz inscrição?'];
  var iEtapa = indices[COLUNA_ETAPA];
  var limpas = 0;

  for (var l = 0; l < dados.length; l++) {
    if (String(dados[l][iProva]).trim() !== VALOR_PADRAO_FAZER_PROVA) continue;
    var inscrito = iInscricao !== undefined && dados[l][iInscricao] === true;
    var temEtapa = iEtapa !== undefined && String(dados[l][iEtapa]).trim() !== '';
    if (inscrito || temEtapa) continue;
    aba.getRange(l + 2, iProva + 1).clearContent();
    limpas++;
  }
  return limpas;
}

// ---------------------------------------------------------------------------
// Alertas de vaga do Gmail (fonte "e-mail" do radar, dez/2026)
// ---------------------------------------------------------------------------

// A busca é FIXA aqui, de propósito: quem tem o token só consegue ler os
// alertas destes remetentes — nunca o resto da caixa, nem escolher outra
// busca. O valor diz qual corpo o radar sabe ler (ver
// scrapers/email_alertas.py): o LinkedIn manda texto com o link de cada
// vaga; no Glassdoor o link só existe no HTML.
var REMETENTES_VAGAS = {
  'jobalerts-noreply@linkedin.com': 'texto',
  'noreply@glassdoor.com': 'html'
};
// O radar roda de 3 em 3 horas; 1 dia de janela cobre ciclo que falhou, e
// vaga repetida o banco do radar já ignora.
var JANELA_EMAILS = '1d';
var MAX_CONVERSAS = 40;

function _emailsDeVagas() {
  var remetentes = Object.keys(REMETENTES_VAGAS);
  var busca = '{' + remetentes.map(function (r) { return 'from:' + r; }).join(' ') + '} newer_than:' + JANELA_EMAILS;
  var limite = new Date(Date.now() - 26 * 60 * 60 * 1000);
  var emails = [];
  GmailApp.search(busca, 0, MAX_CONVERSAS).forEach(function (conversa) {
    conversa.getMessages().forEach(function (mensagem) {
      var remetente = _enderecoDoRemetente(mensagem.getFrom());
      var formato = REMETENTES_VAGAS[remetente];
      // newer_than vale pra conversa inteira; mensagem velha fica de fora.
      if (!formato || mensagem.getDate() < limite) return;
      emails.push({
        remetente: remetente,
        data: mensagem.getDate().toISOString(),
        corpo: formato === 'html' ? mensagem.getBody() : mensagem.getPlainBody()
      });
    });
  });
  return { ok: true, emails: emails };
}

function _enderecoDoRemetente(de) {
  var m = String(de).match(/<([^>]+)>/);
  return (m ? m[1] : String(de)).trim().toLowerCase();
}

// Rode UMA vez pelo editor (selecione autorizar > Executar) pra dar ao
// script a permissão de ler o Gmail e a Agenda. Só lê; não envia, não
// apaga, não marca e não cria evento.
function autorizar() {
  var total = GmailApp.search('from:jobalerts-noreply@linkedin.com newer_than:7d', 0, 5).length;
  Logger.log('Gmail ok. Alertas do LinkedIn nos últimos 7 dias: ' + total);
  var sessoes = _sessoesDeInscricao().sessoes;
  Logger.log('Agenda ok. Horários de inscrição de ontem até daqui a 2 dias: ' + sessoes.length);
}

// ---------------------------------------------------------------------------
// Horários de inscrição da agenda (dez/2026)
// ---------------------------------------------------------------------------

// Evento que conta como horário de inscrição: título com as duas palavras
// (sem diferenciar acento nem maiúscula). "Inscrições em vagas de PO" bate;
// "Inscrição Fatec" não. Devolve SÓ início e fim — nem título, nem
// descrição, nem convidados saem daqui.
var PALAVRAS_SESSAO = ['inscri', 'vaga'];

function _sessoesDeInscricao() {
  var agora = Date.now();
  var de = new Date(agora - 24 * 60 * 60 * 1000);
  var ate = new Date(agora + 2 * 24 * 60 * 60 * 1000);
  var sessoes = CalendarApp.getDefaultCalendar().getEvents(de, ate)
    .filter(function (evento) {
      if (evento.isAllDayEvent()) return false;
      var titulo = _semAcento(evento.getTitle());
      return PALAVRAS_SESSAO.every(function (p) { return titulo.indexOf(p) !== -1; });
    })
    .map(function (evento) {
      return { inicio: evento.getStartTime().toISOString(), fim: evento.getEndTime().toISOString() };
    });
  return { ok: true, sessoes: sessoes };
}

function _semAcento(texto) {
  return String(texto || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

// ---------------------------------------------------------------------------
// Aba principal enxuta (dez/2026)
// ---------------------------------------------------------------------------

// A aba principal fica só com o que ainda pede ação sua: vaga recente que
// você não decidiu, e inscrição com processo em andamento. O resto vai pra
// aba Arquivo, com as mesmas colunas — nada é apagado.
var ABA_ARQUIVO = 'Arquivo';
var DIAS_NA_ABA_PRINCIPAL = 14;
// Colunas que só o robô usa e que você não precisa ver (enxugarPlanilha
// esconde; Exibir > reexibir traz de volta).
var COLUNAS_ESCONDIDAS = ['perfil', 'canal', 'motivo'];

// Pelo editor: selecione enxugarPlanilha > Executar.
function enxugarPlanilha() {
  var lock = LockService.getScriptLock();
  lock.waitLock(30000);
  try {
    var planilha = SpreadsheetApp.getActiveSpreadsheet();
    var aba = _aba();
    var resultado = _arquivar(planilha, aba);
    Logger.log(JSON.stringify(resultado));

    var indices = _indicesPorNome(aba);
    COLUNAS_ESCONDIDAS.forEach(function (nome) {
      var c = _indiceSemCaixa(indices, nome);
      if (c !== undefined) aba.hideColumns(c + 1);
    });
    // Texto longo cortado em vez de quebrado: cada vaga ocupa uma linha só.
    var iRequisitos = _indiceSemCaixa(indices, 'Requisitos');
    if (iRequisitos !== undefined) {
      aba.getRange(1, iRequisitos + 1, aba.getMaxRows(), 1)
        .setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP);
      aba.setRowHeights(2, Math.max(aba.getLastRow() - 1, 1), 21);
    }
  } finally {
    lock.releaseLock();
  }
}

function _arquivar(planilha, aba) {
  var ultima = aba.getLastRow();
  if (ultima < 2) return { ok: true, movidas: 0, ficaram: 0 };
  var largura = aba.getLastColumn();
  var cabecalho = aba.getRange(1, 1, 1, largura).getValues()[0];
  var indices = _indicesPorNome(aba);
  var col = function (nome) { return _indiceSemCaixa(indices, nome); };
  var colunas = {
    inscrevi: col('Fiz inscrição?'), negou: col('Negou'), aceitou: col('Aceitou?'),
    naoGostei: col('Não gostei'), encontrada: col('encontrada_em'),
    fim: col('Fim da inscrição'), etapa: col(COLUNA_ETAPA)
  };
  if (colunas.encontrada === undefined) {
    return { ok: false, erro: 'coluna encontrada_em não encontrada' };
  }

  var hoje = new Date();
  hoje.setHours(0, 0, 0, 0);
  var corte = new Date(hoje.getTime() - DIAS_NA_ABA_PRINCIPAL * 24 * 60 * 60 * 1000);
  var valores = aba.getRange(2, 1, ultima - 1, largura).getValues();
  var mover = valores.map(function (linha) { return _vaiProArquivo(linha, colunas, hoje, corte); });
  var linhasMovidas = valores.filter(function (linha, i) { return mover[i]; });
  if (linhasMovidas.length === 0) return { ok: true, movidas: 0, ficaram: valores.length };

  var arquivo = planilha.getSheetByName(ABA_ARQUIVO) || planilha.insertSheet(ABA_ARQUIVO);
  if (arquivo.getLastRow() === 0 || arquivo.getLastColumn() < largura) {
    arquivo.getRange(1, 1, 1, largura).setValues([cabecalho]).setFontWeight('bold');
    arquivo.setFrozenRows(1);
  }
  // getRange fora da grade dá erro: abre espaço no fim do Arquivo antes.
  var destino = arquivo.getLastRow() + 1;
  var faltam = destino + linhasMovidas.length - 1 - arquivo.getMaxRows();
  if (faltam > 0) arquivo.insertRowsAfter(arquivo.getMaxRows(), faltam);
  arquivo.getRange(destino, 1, linhasMovidas.length, largura).setValues(linhasMovidas);

  // O Sheets não deixa apagar todas as linhas abaixo do cabeçalho congelado.
  if (aba.getMaxRows() - linhasMovidas.length < 2) aba.insertRowsAfter(aba.getMaxRows(), 1);
  // De baixo pra cima, em blocos seguidos: apagar muda o número das linhas
  // de baixo, nunca o das de cima.
  var i = mover.length - 1;
  while (i >= 0) {
    if (!mover[i]) { i--; continue; }
    var fimDoBloco = i;
    while (i >= 0 && mover[i]) i--;
    aba.deleteRows(i + 3, fimDoBloco - i);  // índice j fica na linha j + 2
  }
  return { ok: true, movidas: linhasMovidas.length, ficaram: valores.length - linhasMovidas.length };
}

// Fica na aba principal: inscrição em andamento (sem "Negou"), e vaga que
// você ainda não decidiu, encontrada nos últimos DIAS_NA_ABA_PRINCIPAL dias
// e com inscrição aberta. Vai pro Arquivo: "Não gostei", processo encerrado
// (Negou ou etapa recusado), vaga velha e prazo vencido.
function _vaiProArquivo(linha, colunas, hoje, corte) {
  var marcado = function (i) {
    return i !== undefined && (linha[i] === true || String(linha[i]).toUpperCase() === 'TRUE');
  };
  var etapa = colunas.etapa === undefined ? '' : String(linha[colunas.etapa]).trim();
  if (marcado(colunas.aceitou) || etapa === 'aprovado') return false;
  if (marcado(colunas.inscrevi) || etapa) {
    return marcado(colunas.negou) || etapa === 'recusado';
  }
  if (marcado(colunas.naoGostei)) return true;
  var encontrada = _comoData(linha[colunas.encontrada]);
  if (encontrada && encontrada < corte) return true;
  var fim = colunas.fim === undefined ? null : _comoData(linha[colunas.fim]);
  return Boolean(fim && fim < hoje);
}

// Célula de data pode vir como Date (o Sheets converteu) ou como texto
// "2026-08-20 02:48" / "2026-10-06". Outro formato: null (não decide nada).
function _comoData(valor) {
  if (valor instanceof Date) return valor;
  var m = String(valor || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null;
}

// Acha a linha pelo link e grava só as colunas que existem. Nome de coluna
// comparado sem diferenciar maiúscula ("link" do robô = "Link" renomeado).
// De baixo pra cima: se o link se repetir, vale a linha mais recente.
function _atualizarLinha(aba, link, valores) {
  if (!link) return { ok: false, erro: 'link vazio' };
  var indices = _indicesPorNome(aba);
  var iLink = _indiceSemCaixa(indices, 'link');
  if (iLink === undefined) return { ok: false, erro: 'coluna link não encontrada' };
  if (aba.getLastRow() < 2) return { ok: false, erro: 'planilha sem vagas' };

  var links = aba.getRange(2, iLink + 1, aba.getLastRow() - 1, 1).getValues();
  for (var i = links.length - 1; i >= 0; i--) {
    if (links[i][0] !== link) continue;
    var numeroLinha = i + 2;
    var gravadas = [];
    for (var nome in valores) {
      var c = _indiceSemCaixa(indices, nome);
      if (c === undefined) continue;
      var valor = valores[nome];
      var celula = aba.getRange(numeroLinha, c + 1);
      if (nome === COLUNA_DATA_INSCRICAO && valor) {
        // "2026-12-03" -> data de verdade (meio-dia evita virar o dia
        // anterior por fuso), no mesmo formato do onEdit.
        celula.setValue(new Date(valor + 'T12:00:00')).setNumberFormat('dd/mm/yyyy');
      } else {
        celula.setValue(valor);
      }
      gravadas.push(nome);
    }
    return { ok: true, linha: numeroLinha, colunas: gravadas };
  }
  return { ok: false, erro: 'link não encontrado na planilha' };
}

function _indiceSemCaixa(indices, nome) {
  var alvo = String(nome).trim().toLowerCase();
  for (var chave in indices) {
    if (chave.toLowerCase() === alvo) return indices[chave];
  }
  return undefined;
}

// Gatilho simples (não precisa publicar de novo): quando a etapa vira
// "inscrito" e a data está vazia, preenche com hoje.
function onEdit(e) {
  if (!e || !e.range) return;
  var aba = e.range.getSheet();
  if (aba.getName() !== _aba().getName() || e.range.getRow() < 2) return;

  var indices = _indicesPorNome(aba);
  if (!(COLUNA_ETAPA in indices) || !(COLUNA_DATA_INSCRICAO in indices)) return;
  if (e.range.getColumn() !== indices[COLUNA_ETAPA] + 1) return;
  if (String(e.range.getValue()).trim() !== 'inscrito') return;

  var celulaData = aba.getRange(e.range.getRow(), indices[COLUNA_DATA_INSCRICAO] + 1);
  if (celulaData.getValue() === '') {
    celulaData.setValue(new Date()).setNumberFormat('dd/mm/yyyy');
  }
}
