import logging
import signal
import time

from .config import Settings
from .postgres_store import PostgresStore
from .storage import make_minio_store
from .worker import FeedbackWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("dateloop.worker")


def main():
    settings = Settings()
    store = PostgresStore(settings.database_url)
    object_store = make_minio_store(settings)
    worker = FeedbackWorker(store, object_store, settings)

    stopping = False

    def stop(signum, frame):
        nonlocal stopping
        stopping = True
        logger.info("worker stop requested (signal=%s)", signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    logger.info("worker started; interval=%ss", settings.worker_interval_sec)

    try:
        while not stopping:
            try:
                store.worker_heartbeat()
                result = worker.run_once()
                if result["processed"]:
                    logger.info("worker result: %s", result)
            except Exception:
                logger.exception("worker iteration failed")
            time.sleep(settings.worker_interval_sec)
    finally:
        worker.close()
        logger.info("worker stopped")


if __name__ == "__main__":
    main()
