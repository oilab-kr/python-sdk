"""Handlers whose module puts the key back in the handler process, as an app that loads a .env file on import would.

The test process imported this module at collection, before the marker was set; the handler process imports it again
(spawn) with the marker inherited, so only there is the key written.
"""

import os

if os.environ.get("OILAB_TEST_PUT_KEY_BACK"):
    for key in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY'):
        os.environ[key] = "from-dotenv"


def report_env(inputs, ctx):
    return {"key": "present" if any(k in os.environ for k in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY')) else "absent"}


def setup_that_loads_dotenv():
    assert all(k not in os.environ for k in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY'))
    for key in ('OILAB_SERVICE_KEY', 'OILAB_SERVICE_KEY_FILE', 'OILAB_WORKER_KEY'):
        os.environ[key] = "from-dotenv"
    return None
