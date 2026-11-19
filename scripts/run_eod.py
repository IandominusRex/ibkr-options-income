"""Entrypoint: python -m scripts.run_eod"""

from src.orchestrator.eod_report import main
from src.storage.process_starts import record_process_start

if __name__ == "__main__":
    record_process_start("eod")
    main()
