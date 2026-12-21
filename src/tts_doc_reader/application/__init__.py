"""Application services (hexagonal architecture).

Driving adapters (FastAPI app, CLI) call these services; driven adapters
(extractors, TTS engines, storage) implement the ports they depend on.
Business rules live here and in the domain modules — never in `app.py`.
"""
