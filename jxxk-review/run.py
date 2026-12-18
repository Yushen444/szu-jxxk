import sys
from pathlib import Path

import uvicorn

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    uvicorn.run("app.main:app", host="127.0.0.1", port=8787, reload=False, log_level="info")
