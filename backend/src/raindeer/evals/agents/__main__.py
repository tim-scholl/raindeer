import sys

from raindeer.evals.agents.cli import main
from raindeer.log import configure_logging

# Progress goes to stdout as plain lines; JSON log lines only for warnings and above.
configure_logging("WARNING")
sys.exit(main())
