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


def sessoes_padrao(dia: date, padrao: dict[int, tuple[int, int]],
                   dias: int = 1) -> list[datetime]:
    """Horários fixos de `dias` dias a partir de `dia` (`padrao`: dia da
    semana, 0 = segunda -> (hora, minuto) em Brasília). Plano B quando a
    agenda não responde."""
    sessoes = []
    for i in range(dias):
        d = dia + timedelta(days=i)
        if d.weekday() in padrao:
            hora, minuto = padrao[d.weekday()]
            sessoes.append(datetime.combine(d, time(hora, minuto), tzinfo=FUSO_BRASILIA))
    return sessoes


def tem_sessao_no_dia(sessoes: list[datetime], dia: date) -> bool:
    """Algum horário de inscrição em `dia` (data de Brasília)?"""
    return any(s.astimezone(FUSO_BRASILIA).date() == dia for s in sessoes)


def proxima_sessao(sessoes: list[datetime], agora: datetime) -> datetime | None:
    """O próximo horário de inscrição que ainda não começou."""
    futuras = [s for s in sessoes if s > agora]
    return min(futuras) if futuras else None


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


DIAS_DA_SEMANA = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def descrever_sessao(inicio: datetime, hoje: date) -> str:
    """'amanhã (terça) às 20h15' ou 'quinta, 17/12 às 20h00'."""
    local = inicio.astimezone(FUSO_BRASILIA)
    dia_semana = DIAS_DA_SEMANA[local.weekday()]
    hora = f"{local:%H}h{local:%M}"
    if local.date() == hoje + timedelta(days=1):
        return f"amanhã ({dia_semana}) às {hora}"
    return f"{dia_semana}, {local:%d/%m} às {hora}"
