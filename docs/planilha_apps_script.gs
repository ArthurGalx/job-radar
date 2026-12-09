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
 * últimas 24h (ver _emailsDeVagas). Depois de colar esta versão:
 *   1. selecione a função autorizarGmail e clique em Executar — o Google
 *      pede permissão pra ler o Gmail; aceite;
 *   2. publique de novo (mesmo passo a passo de cima: Nova versão).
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

    // Botões da lista do dia no Telegram ("Me inscrevi"/"Pular"): atualiza
    // a linha existente em vez de criar uma nova.
    if (corpo.acao === 'atualizar') {
      return _resposta(_atualizarLinha(aba, corpo.link, corpo.valores || {}));
    }

    var colunas = corpo.colunas;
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
    var cabecalho = aba.getRange(1, 1, 1, aba.getLastColumn()).getValues()[0];
    var indicePorNome = {};
    for (var c = 0; c < cabecalho.length; c++) {
      indicePorNome[String(cabecalho[c]).trim()] = c;
    }

    // Coluna que o robô manda e a planilha ainda não tem: cria no fim.
    for (var n = 0; n < colunas.length; n++) {
      if (!(colunas[n] in indicePorNome)) {
        var nova = aba.getLastColumn() + 1;
        aba.getRange(1, nova).setValue(colunas[n]).setFontWeight('bold');
        indicePorNome[colunas[n]] = nova - 1;
      }
    }

    // Dedup por link: o banco do radar já evita reprocessar a mesma vaga,
    // mas o jobs.db pode ser restaurado de um commit antigo (o workflow
    // versiona o banco e faz rebase em caso de push concorrente) e aí a
    // mesma vaga voltaria a ser "nova". A planilha é a cópia que você
    // anota à mão — duplicar linha aqui custa mais caro do que uma
    // varredura de coluna a cada POST.
    var indiceLink = colunas.indexOf('link');
    if (indiceLink !== -1 && aba.getLastRow() > 1) {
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
      valores[indicePorNome[colunas[j]]] = (valor === undefined || valor === null) ? '' : valor;
    }
    aba.appendRow(valores);
    _prepararLinhaNova(aba, aba.getLastRow(), indicePorNome);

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

// Rode UMA vez pelo editor (selecione autorizarGmail > Executar) pra dar ao
// script a permissão de ler o Gmail. Só lê; não envia, não apaga, não marca.
function autorizarGmail() {
  var total = GmailApp.search('from:jobalerts-noreply@linkedin.com newer_than:7d', 0, 5).length;
  Logger.log('Permissão ok. Alertas do LinkedIn nos últimos 7 dias: ' + total);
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
