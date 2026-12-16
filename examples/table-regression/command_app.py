"""The same model registered as a command: the worker starts predict.py for every run and does the rest.

Run from this folder:  OILAB_API_URL=https://api.oilab.kr OILAB_SERVICE_KEY_FILE=… oilab-worker run command_app:worker
For R, Julia or C++ put the program in the list instead: ["Rscript", "predict.R"].
"""

import sys

from oilab import Worker

worker = Worker(model_files=["model/coefficients.json"])
worker.command(None, [sys.executable, "predict.py"])

if __name__ == "__main__":
    worker.run()
