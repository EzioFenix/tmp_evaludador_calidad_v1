"""Arranque: python run.py  (en Windows el guard __main__ es obligatorio)."""
if __name__ == "__main__":
    from pathlib import Path

    import uvicorn
    from dotenv import load_dotenv

    # Antes de importar app: la configuracion se lee del entorno. Lo ya definido manda.
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", encoding="utf-8-sig")

    from app import config
    uvicorn.run("app.main:app", host=config.HOST, port=config.PUERTO)
