from pydantic_settings import BaseSettings
from functools import lru_cache
from typing import Optional, Literal

class Settings(BaseSettings):
    AGENT_DEMO: bool = False
    AGENT_DECISION_MODE: Literal["native", "json"] = "native"
    AGENT_ENABLED: bool = True
    VLM_MODEL: str = ""
    VLM_BASE_URL: str = ""
    VLM_API_KEY: str = ""
    VLM_TIMEOUT: float = 30.0
    VLM_MAX_TOKENS: int = 700
    ASR_MODEL: str = ""
    ASR_BASE_URL: str = ""
    ASR_API_KEY: str = ""
    ASR_TIMEOUT: float = 20.0
    ASR_MAX_BYTES: int = 4 * 1024 * 1024
    GUEST_ASR_DAILY_LIMIT: int = 10
    GUEST_ASR_IP_DAILY_LIMIT: int = 50
    CHAT_UPLOAD_DIR: str = ""
    GUEST_VISION_DAILY_LIMIT: int = 3
    GUEST_VISION_IP_DAILY_LIMIT: int = 15
    GUEST_DAILY_LIMIT: int = 10
    GUEST_IP_DAILY_LIMIT: int = 50
    DEV_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    # 数据库配置
    MYSQL_IP: str
    MYSQL_PORT: str
    MYSQL_BASE: str
    MYSQL_USER: str
    MYSQL_PASSWORD: str
    
    # JWT配置
    SECRET_KEY: str
    
    # LLM API配置
    AIHUBMIX_API_KEY: str = "your-api-key"
    AIHUBMIX_BASE_URL: str = "your-base-url"
    AIHUBMIX_MODEL: str = "your-model"
    
    # Milvus配置
    MILVUS_HOST: str = ""
    MILVUS_PORT: str = ""
    MILVUS_DATABASE: str = ""
    MILVUS_COLLECTION: str = ""
    RAG_COLLECTION: str = "knowledgequery_m2_minilm_cosine_v1"
    RAG_EMBEDDING_MODEL: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    RAG_EMBEDDING_DIMENSION: int = 384
    RAG_QUERY_PREFIX: str = ""
    RAG_INDEX_TYPE: Literal["", "FLAT"] = ""
    RAG_MILVUS_URI: str = ""
    RAG_BUILD_DENSE: bool = False
    RETRIEVER_MODE: Literal["lexical", "dense", "hybrid"] = "lexical"
    RAG_RERANK_MODEL: str = ""
    RAG_CANDIDATE_K: int = 10
    RAG_RERANK_K: int = 10

    # Neo4j配置
    NEO4J_URI: str = ""
    NEO4J_USERNAME: str = ""
    NEO4J_PASSWORD: str = ""
    NEO4J_MAX_CONNECTION_LIFETIME: int = 3600
    NEO4J_MAX_CONNECTION_POOL_SIZE: int = 50
    NEO4J_CONNECTION_TIMEOUT: int = 30
    
    # 并行处理配置
    TOKENIZERS_PARALLELISM: bool = False  # 控制HuggingFace tokenizers并行性

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True

settings = Settings()

# 设置环境变量以解决警告
import os
os.environ["GRPC_ENABLE_FORK_SUPPORT"] = "1"
os.environ["TOKENIZERS_PARALLELISM"] = str(settings.TOKENIZERS_PARALLELISM).lower()

