"""Quando mandar a lista de vagas: nos horários de inscrição da agenda.

Dez/2026: o usuário passou a se inscrever só nos horários marcados no
Google Calendar ("Inscrições em vagas de PO", terça e quinta à noite), não
todo dia. A lista diária das 20h virou ruído nos outros dias; agora ela sai
poucas horas antes de cada horário, com as melhores vagas acumuladas desde a
lista anterior.

Os horários vêm do Apps Script da planilha (ação "agenda", ver
exporters/sheets.py), que lê a agenda do próprio usuário. Se o Apps Script
ainda não tiver a ação, ou não responder, vale SESSOES_PADRAO (config.py).

Funções puras: recebem o "agora" e devolvem datetimes, pra dar pra testar
sem relógio nem rede.
"""

from datetime import date, datetime, time, timedelta, timezone

FUSO_BRASILIA = timezone(timedelta(hours=-3))


def sessoes_padrao(dia: date, padrao: dict[int, tuple[int, int]]) -> list[datetime]:
    """Horários fixos do dia (`padrao`: dia da semana, 0 = segunda ->
    (hora, minuto) em Brasília). Plano B quando a agenda não responde."""
    if dia.weekday() not in padrao:
        return []
    hora, minuto = padrao[dia.weekday()]
    return [datetime.combine(dia, time(hora, minuto), tzinfo=FUSO_BRASILIA)]


def sessao_da_vez(sessoes: list[datetime], agora: datetime,
                  antecedencia: timedelta) -> datetime | None:
    """Início da sessão de HOJE (dia de Brasília) cuja lista já pode sair:
    faltam no máximo `antecedencia` pra ela começar, ou ela já começou.

    A lista sai no fim do ciclo do robô, e um ciclo leva 1h30-2h. Com o cron
    das 17h e sessão às 20h, `antecedencia` de 3h faz a lista sair no ciclo
    das 17h (por volta das 18h30), antes da sessão. Se esse ciclo falhar, o
    das 20h manda atrasado — melhor que não mandar.

    Se houver mais de uma no dia, vale a mais recente: cada sessão tem a
    sua lista (quem chama guarda o início da última enviada)."""
    hoje = agora.astimezone(FUSO_BRASILIA).date()
    devidas = [
        s for s in sessoes
        if s.astimezone(FUSO_BRASILIA).date() == hoje and agora >= s - antecedencia
    ]
    return max(devidas) if devidas else None
