from datetime import timezone
from zoneinfo import ZoneInfo

from flask import current_app


def format_datetime_local(value):
    if value is None:
        return 'N/D'

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    timezone_name = current_app.config.get('APP_TIMEZONE', 'America/Caracas')
    local_datetime = value.astimezone(ZoneInfo(timezone_name))
    return local_datetime.strftime('%Y-%m-%d %H:%M')
