"""Summarize time evidence from an already validated formal tender snapshot."""
from datetime import datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))


def observation_summary(snapshot, current):
    """Return None for future evidence, otherwise the full observed time range."""
    current = current.astimezone(TAIPEI)
    report = snapshot['report']
    observations = [datetime.fromisoformat(page['observed_at']).astimezone(TAIPEI)
                    for page in report['pages']]
    first, last = min(observations), max(observations)
    if (last > current or datetime.fromisoformat(snapshot['started_at']) > current
            or ('generated_at' in report and datetime.fromisoformat(report['generated_at']) > current)):
        return None
    days = (current.date() - first.date()).days
    if days == 0:
        message = '今天取得的快照'
    elif first.date() == last.date():
        message = f'{days} 天前取得的快照；請核對原公告'
    else:
        message = f'跨日取得；最早一頁為 {days} 天前；請核對原公告'
    return dict(message=message, observed_from=first.isoformat(timespec='seconds'),
                observed_at=last.isoformat(timespec='seconds'))
