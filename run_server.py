import sys
import os
import uvicorn

if __name__ == "__main__":
    loop_val = "asyncio:ProactorEventLoop" if sys.platform == "win32" else "auto"
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        reload_dirs=["app"],
        loop=loop_val,
    )

