from contextlib import asynccontextmanager
from fastapi import FastAPI 
from agent.mcp_connect import mcp_client
from agent.graph import build_graph 

@asynccontextmanager
async def lifespan(app:FastAPI):
    tools = await mcp_client.get_tools()
    
    app.state.analyst_graph = build_graph(tools)
    
    print(f"AI Analyst initialized with {len(tools)} MCP tools.")
    
    yield 
    
app = FastAPI(
    title = "AI Data Analyst API",
    description = "Natural language interface for database analytics",
    version = "1.0.0",
    lifespan = lifespan
)

@app.get("/health")
async def health_check():
    return {
        "status":"healthy",
        "service":"AI Data Analyst API"
    }