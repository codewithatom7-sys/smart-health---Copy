from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from database import engine, Base
import models
from routers import router

# 1. Ensure database tables exist
Base.metadata.create_all(bind=engine)

app = FastAPI()

# 2. CORS Middleware Setup (Fixes the OPTIONS 404 error)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins (good for hackathons/local dev)
    allow_credentials=True,
    allow_methods=["*"],  # Allows POST, GET, OPTIONS, etc.
    allow_headers=["*"],  # Allows Authorization headers
)

# 3. Include your API Endpoints (Crucial: connects routers.py to main.py)
app.include_router(router)

# 4. Mount the frontend static files
app.mount("/app", StaticFiles(directory="static", html=True), name="static")

# --- Base Health Checks ---
@app.get("/")
def read_root():
    return {"message": "Smart Health backend is running"}

@app.get("/test-db")
def test_db():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"database": "connected successfully"}
    except Exception as e:
        return {"database": "connection failed", "error": str(e)}