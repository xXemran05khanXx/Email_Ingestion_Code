"""Entry point: runs the Outlook ingest pipeline on a fixed interval."""
import logging
import time

from mail_ingest.config import load_settings
from mail_ingest.utils import setup_logging
from mail_ingest.pipeline import run_once

log = logging.getLogger("main")


def main():
    setup_logging()
    settings = load_settings()
    log.info("Outlook Mail Scheduler Started | interval: %ss", settings.interval_seconds)

    while True:
        start = time.time()
        try:
            run_once(settings)
        except Exception as error:
            log.error("Mail reader failed: %s", error)

        sleep_time = max(0, settings.interval_seconds - (time.time() - start))
        log.info("Next run in %.1f seconds.", sleep_time)
        time.sleep(sleep_time)


if __name__ == "__main__":
    main()
