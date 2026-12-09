from fastapi import FastAPI 

app = FastAPI(
    title = "AI Data Analyst API",
    description = "Natural language interface for database analytics",
    version = "1.0.0",
)

@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "AI Data Analyst API"
    }