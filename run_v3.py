"""Start VitriFit 3 on this computer and open it in the browser."""
import threading
import webbrowser

import uvicorn

from vitrifit3.api import DIST, PORT

if __name__ == "__main__":
    if not DIST.is_dir():
        raise SystemExit("The interface is not built yet. Run: cd vitrifit2/web, npm ci, npm run build:v3")
    threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{PORT}"]).start()
    uvicorn.run("vitrifit3.api:app", host="127.0.0.1", port=PORT)
