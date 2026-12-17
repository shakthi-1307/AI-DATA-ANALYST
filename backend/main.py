import json 
import logging 
from contextlib import asynccontextmanager
from fastapi import FastAPI,HTTPException 
from pydantic import BaseModel,Field 
from langchain_core.messages import HumanMessage,AIMessage,ToolMessage 
from agent.mcp_connect import mcp_client 
from agent.graph import build_graph 
from typing import Any
from fastapi.middleware.cors import CORSMiddleware
logging.basicConfig(level = logging.INFO)
logger = logging.getLogger(__name__)

class AnalyticsRequest(BaseModel):
    question : str = Field(
        min_length = 3,
        max_length = 1000,
        description = "Natural-language analytics question",
    )

class AnalyticsResponse(BaseModel):
    question:str
    answer:str
    sql_queries:list[str]
    database_results: list[dict[str,Any]]
    retry_count:int
    
def get_message_text(content):
    if isinstance(content,str):
        return content 
    
    if isinstance(content,list):
        return "/n".join(
            block.get("text","")
            for block in content
            if isinstance(block,dict) and block.get("type") == "text"
        )
        
    return str(content)

def parse_tool_result(content):
    text = get_message_text(content)
    
    try:
        return json.loads(text)
    except (json.JSONDecodeError,TypeError):
        return {"raw_output":text}
    
@asynccontextmanager 
async def lifespan(app:FastAPI):
    tools = await mcp_client.get_tools()
    
    app.state.analyst_graph = build_graph(tools)
    
    logger.info("AI Analyst initialized with %d MCP tools.",len(tools))
    
    yield 

app = FastAPI(
    title="AI Data Analyst API",
    description="Natural language interface for database analytics",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health_check():
    return {
        "status":"healthy",
        "service":"AI Data Analyst API"
    }
    
@app.post(
    "/api/analytics/ask",
    response_model = AnalyticsResponse,)
async def ask_analytics(request:AnalyticsRequest):
    try:
        result = await app.state.analyst_graph.ainvoke(
            {
                "messages":[
                    HumanMessage(content = request.question)
                ],
                "sql_retry_count":0
            },
            config = {"recursion_limit":15},
        )
        
        messages = result.get("messages",[])
        
        sql_queries = []
        database_results = []
        
        for message in messages:
            if isinstance(message,AIMessage):
                for tool_call in message.tool_calls:
                    if tool_call.get("name") == "run_readonly_query":
                        sql = tool_call.get("args",{}).get("sql")
                        
                        if sql:
                            sql_queries.append(sql)
                        
            elif isinstance(message,ToolMessage):
                if message.name == "run_readonly_query":
                    database_results.append(
                        parse_tool_result(message.content)
                    )
        
        final_answer = next(
            (
                get_message_text(message.content)
                for message in reversed(messages)
                if isinstance(message,AIMessage)
                and not message.tool_calls
            ),
            "No answer was generated.",
        )
        
        return {
            "question":request.question,
            "answer":final_answer,
            "sql_queries":sql_queries,
            "database_results":database_results,
            "retry_count":result.get("sql_retry_count",0),
        }
    except Exception:
        logger.exception("Analytics request failed")
        raise HTTPException(
            status_code = 500,
            detail = "The analytics request could not be completed."
        )