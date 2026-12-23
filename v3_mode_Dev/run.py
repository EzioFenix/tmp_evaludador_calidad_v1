"""Arranque del modo dev: python run.py"""
if __name__ == "__main__":
    import uvicorn

    import servidor

    # Solo local: muestra el contenido de los documentos y no hay autenticación.
    uvicorn.run(servidor.app, host="127.0.0.1", port=servidor.PUERTO)
