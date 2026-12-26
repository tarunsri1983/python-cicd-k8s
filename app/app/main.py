from fastapi import FastAPI

app = FastAPI(title="python-service")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "python-service", "status": "running"}
