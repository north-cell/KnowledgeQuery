# KnowledgeQuery · 宫阙问知

面向博物馆文化遗产的知识问答系统，采用 Vue 3 + FastAPI 前后端分离架构，支持普通问答、基于 RAG 的知识库问答、基于 Neo4j 的知识图谱问答，以及个人知识库管理。用户可以查看检索资料、Cypher 查询和图谱关系等执行过程。

## 项目部署

以下以 Windows PowerShell 为例，适用于本地开发和演示。

### 1. 环境准备

- Python 3.12
- Node.js 22
- Docker Desktop（包含 Docker Compose，使用 WSL 2 后端）

在项目根目录（包含 `compose.yaml` 的目录）复制配置模板。

```powershell
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env
```

编辑 `backend/.env`，填写以下配置，其余参数可使用模板默认值。

| 配置项 | 说明 |
| --- | --- |
| `MYSQL_PASSWORD` | 自行设置 MySQL 应用账户密码 |
| `NEO4J_PASSWORD` | 自行设置 Neo4j 密码，至少 8 个字符 |
| `SECRET_KEY` | 自行生成 JWT 签名密钥 |
| `AIHUBMIX_API_KEY` | 大模型服务的 API Key |
| `AIHUBMIX_BASE_URL` | OpenAI 兼容接口地址，默认 https://aihubmix.com/v1 |
| `AIHUBMIX_MODEL` | 模型名称，默认 `deepseek-flash` |

可以运行 `python -c "import secrets; print(secrets.token_hex(32))"` 生成随机密码和密钥。若更换模型名称，请同步调整 `frontend/src/components/chat/ChatMain.vue` 中的 `availableModels`。

前端默认接口地址为 `http://127.0.0.1:9988/v1/api`。

### 2. 部署 MySQL、Neo4j 和 Milvus

启动 Docker Desktop，在项目根目录运行以下命令，一次性部署三个数据库。

```powershell
docker compose --env-file backend/.env up -d
docker compose --env-file backend/.env ps
```

[compose.yaml](compose.yaml) 已配置所需镜像、端口、数据卷及 Milvus 的配套服务 etcd、MinIO。

| 数据库 | 版本 | 默认连接地址 | 用途 |
| --- | --- | --- | --- |
| MySQL | 8.0.31 | `127.0.0.1:3306` | 用户、会话、知识库和文档 |
| Neo4j | 5.26.34 | `bolt://127.0.0.1:7687` | 文物知识图谱 |
| Milvus | 2.4.4 | `127.0.0.1:19530` | 文档向量存储与检索 |

MySQL 首次启动时自动创建数据库 `knowledge_query_db` 和应用账户 `knowledgequery`，密码使用 `MYSQL_PASSWORD`。Neo4j 默认账户为 `neo4j`，密码使用 `NEO4J_PASSWORD`。Milvus 使用 Standalone 模式，集合由后端入库时自动创建。

等待 MySQL、Milvus 显示 `healthy`，并确认可以打开 [Neo4j Browser](http://127.0.0.1:7474)。已有数据卷时使用原有账户密码。

### 3. 安装后端依赖并初始化数据

在项目根目录执行以下命令。

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

**MySQL 和 Milvus**

初始化 MySQL 数据表，下载中文 Embedding 模型，将国博公共资料导入知识库并构建 Milvus 向量索引。

```powershell
.\venv\Scripts\python.exe -m core.databases.migrate_agent
.\venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-base-zh-v1.5')"
.\venv\Scripts\python.exe -m services.knowledgebase.ingest --rebuild-dense
```

首次下载模型需要联网，入库成功后会显示 `ready` 和 `dense_ready=True`。若暂时无法下载模型，可在 `backend/.env` 中设置 `RAG_BUILD_DENSE=false`、`RETRIEVER_MODE=lexical`，跳过模型下载，运行 `.\venv\Scripts\python.exe -m services.knowledgebase.ingest` 即可体验关键词检索。

**Neo4j**

打开 [http://127.0.0.1:7474](http://127.0.0.1:7474)，使用配置的 Neo4j 账号登录，在 Neo4j Browser 中运行以下 Cypher，导入项目根目录的 `british-museum.csv`。

```cypher
LOAD CSV WITH HEADERS FROM 'file:///british-museum.csv' AS row
WITH row, linenumber() AS sourceRow
MERGE (m:Museum {museum_name: '大英博物馆 (British Museum)'})
MERGE (r:CulturalRelic {source: 'british-museum.csv', source_row: sourceRow})
SET r.name = coalesce(row.name, ''), r.dynasty = coalesce(row.dynasty, ''),
    r.type = coalesce(row.type, ''), r.description = coalesce(row.description, ''),
    r.author = coalesce(row.Author, ''), r.size = coalesce(row.size, ''),
    r.material_name = coalesce(row.materials, ''), r.matrials = coalesce(row.materials, ''),
    r.entry_time = coalesce(row.entry_time, '')
MERGE (r)-[:所在博物馆]->(m)
FOREACH (ignored IN CASE WHEN coalesce(row.`图片URL`, '') STARTS WITH 'http' THEN [1] ELSE [] END |
    MERGE (i:Image {img_url: row.`图片URL`})
    SET i.description = coalesce(row.name, '')
    MERGE (r)-[:HAS_IMAGE]->(i)
)
```

在 `backend` 目录执行以下命令，继续导入普林斯顿大学艺术博物馆和哈佛艺术博物馆的馆藏数据。

```powershell
.\venv\Scripts\python.exe import_museum_graph.py
```

### 4. 启动后端

在 `backend` 目录运行以下命令。

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 9988
```

启动后可访问 [FastAPI 接口文档](http://127.0.0.1:9988/docs)。

### 5. 启动前端

另开一个终端，在项目根目录执行以下命令。

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

访问 [http://127.0.0.1:5173](http://127.0.0.1:5173)，注册并登录后即可使用。

停止项目时，在前后端终端按 Ctrl+C，再在项目根目录运行 `docker compose --env-file backend/.env stop`，数据库数据将保存在 Docker 数据卷中。

## 页面展示

以下为当前前端的页面截图，问答及执行过程使用演示数据。

### 账号登录

![账号登录](screenshots/login.png)

### 知识图谱问答首页

![知识图谱问答首页](screenshots/graph-home.png)

### 知识库问答与检索过程

![知识库问答与检索过程](screenshots/knowledge-qa.png)

### 知识图谱问答与图谱可视化

![知识图谱问答与图谱可视化](screenshots/graph-qa.png)
