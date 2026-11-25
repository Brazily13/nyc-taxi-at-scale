"""AWS Lambda entry point: API Gateway (HTTP API, payload v2) events -> the FastAPI app."""
from mangum import Mangum

from api.main import app

handler = Mangum(app, lifespan="off")
