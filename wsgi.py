"""Production WSGI entrypoint for Gunicorn."""

from document_ai import create_app

app = create_app()
