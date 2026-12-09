import logging
from datetime import datetime, timedelta, timezone

from app.core.config import LOG_LEVEL

moscow_tz = timezone(timedelta(hours=3), name="Europe/Moscow")

log_level = getattr(logging, LOG_LEVEL, logging.WARNING)


class MoscowTimeFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=moscow_tz)
        return dt.strftime(datefmt or "%Y-%m-%d %H:%M:%S")


class SuccessfulHealthcheckFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        return not (
            isinstance(args, tuple)
            and len(args) == 5
            and args[1] == "GET"
            and isinstance(args[2], str)
            and args[2].split("?", 1)[0] == "/auth/health"
            and isinstance(args[4], int)
            and 200 <= args[4] < 300
        )


formatter = MoscowTimeFormatter(fmt="%(asctime)s %(levelname)s %(name)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

handler = logging.StreamHandler()
handler.setFormatter(formatter)

logging.root.handlers = []
logging.root.addHandler(handler)
logging.root.setLevel(log_level)

logging.getLogger("uvicorn.access").addFilter(SuccessfulHealthcheckFilter())
