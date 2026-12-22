"""HTTP driving adapter: FastAPI controllers + wire schemas + framing.

Controllers stay thin: parse/validate the request, call an application
service, serialize the result. Business rules live in `application/`
and the domain modules — never here.
"""
