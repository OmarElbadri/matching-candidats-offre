import os
import uvicorn
from app.main import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))

    print("========== TALENTMATCH DIAGNOSTIC ==========", flush=True)
    print(f"PORT: {port}", flush=True)
    print(f"APP TITLE: {app.title}", flush=True)
    print("REGISTERED ROUTES:", flush=True)

    for route in app.routes:
        path = getattr(route, "path", None)
        if path:
            print(f" - {path}", flush=True)

    print("============================================", flush=True)

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=port,
    )
