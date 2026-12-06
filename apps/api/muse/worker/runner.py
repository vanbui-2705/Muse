from __future__ import annotations

from muse.config import AppConfig
from muse.container import build_container
from muse.logging_utils import configure_logging


def main() -> None:
    cfg = AppConfig()
    configure_logging(cfg.log_level)
    container = build_container(cfg)
    container.worker.run_forever()


if __name__ == "__main__":
    main()
