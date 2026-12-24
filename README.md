# KnowledgeQuery · 宫阙问知

面向博物馆文化遗产的多模式知识问答系统，采用 Vue 3 + FastAPI 前后端分离架构。支持普通问答、知识库问答和知识图谱问答。

## 1. 项目功能

| 模式 | 功能 |
| --- | --- |
| 普通问答 | 通过 OpenAI 兼容的大模型服务进行对话 |
| 知识库问答 | 选择公共或个人知识库，检索资料后生成回答 |
| 知识图谱问答 | 将问题转换为 Cypher，使用 Neo4j 中的文物和博物馆数据辅助回答 |
| 知识库管理 | 创建个人库、上传与解析文件、预览片段、同名更新和删除 |

```mermaid
flowchart LR
    UI["Vue 3 前端"] --> API["FastAPI 后端"]
    API --> DB["MySQL<br/>用户、会话、知识库、文档"]
    API --> RAG["统一 RAG 检索"]
    RAG --> VDB["Milvus<br/>向量索引"]
    API --> KG["Neo4j<br/>文物知识图谱"]
    API --> LLM["OpenAI 兼容模型服务"]
```

目前的 RAG 支持 BM25、向量检索、RRF 混合检索、可选 CrossEncoder 重排，以及复合问题拆分。项目随附的公开资料包括国博初始语料的 923 个文档片段，以及大英博物馆、普林斯顿大学艺术博物馆和哈佛艺术博物馆去重后的 7767 条馆藏记录。MySQL 用户和聊天记录、完整 Neo4j 数据库、已有向量索引与本地模型文件均由各部署环境独立建立。

## 2. 在新电脑上部署

以下以 Windows PowerShell 为主，也提供 Linux/macOS 的主要命令。所有服务默认仅在本机运行，适合开发、课程展示和试用。

### 2.1 准备环境

| 软件 | 建议版本 |
| --- | --- |
| Python | 3.12.x（已验证 3.12.8） |
| Node.js | 22.x LTS（已验证 22.15.0） |
| Docker Desktop / Docker Engine | 安装 Docker Compose V2，Windows 使用 WSL 2 后端 |
| 硬件 | 建议 16 GB 及以上内存，并预留足够的 Docker 镜像、Python 依赖和模型磁盘空间 |

确认以下命令可以运行：

```powershell
python --version
node --version
npm --version
docker --version
docker compose version
```

将收到的源码压缩包解压，然后进入包含本 README 的 `KnowledgeQuery` 目录。

### 2.2 创建自己的环境配置

在项目根目录执行：

```powershell
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env
```

Linux/macOS 对应命令：

```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

编辑 `backend/.env`，替换模板中的占位值。MySQL 密码、Neo4j 密码、JWT 签名密钥建议分别独立生成。执行下列命令可获得一个随机十六进制字符串，重复运行可生成互不相同的值：

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

重要配置如下（完整字段已写入模板）。

| 配置项 | 说明 |
| --- | --- |
| `MYSQL_IP` / `MYSQL_PORT` | 默认 `127.0.0.1:3306` |
| `MYSQL_BASE` / `MYSQL_USER` | 默认 `knowledge_query_db` / `knowledgequery`，Compose 首次启动会创建 |
| `MYSQL_PASSWORD` | 自己生成的数据库应用账户密码 |
| `SECRET_KEY` | 自己生成的 JWT 签名密钥 |
| `AIHUBMIX_API_KEY` | 自己的 OpenAI 兼容服务 API Key |
| `AIHUBMIX_BASE_URL` | 服务商提供的 OpenAI 兼容入口，模板使用 `https://aihubmix.com/v1` |
| `AIHUBMIX_MODEL` | 模型标识，当前前端普通问答、知识库问答及图谱问答的选择项为 `deepseek-flash` |
| `MILVUS_HOST` / `MILVUS_PORT` | 默认 `127.0.0.1:19530` |
| `RAG_MILVUS_URI` | 默认留空，表示连接 Docker 中的 Milvus Standalone |
| `RAG_COLLECTION` | 国博 BGE 集合 `knowledgequery_nmc_bge_base_zh_v15_cosine_v1`，由主项目创建 |
| `RAG_EMBEDDING_MODEL` / `RAG_EMBEDDING_DIMENSION` | BGE 中文模型或本地模型路径，768 维 |
| `RAG_QUERY_PREFIX` / `RAG_INDEX_TYPE` | 检索问题的模型指令前缀，使用 FLAT 精确向量检索 |
| `NEO4J_URI` / `NEO4J_USERNAME` | 默认 `bolt://127.0.0.1:7687` / `neo4j` |
| `NEO4J_PASSWORD` | 自己生成的 Neo4j 密码，至少 8 个字符 |

使用 AIHubMix 时可参考其 [OpenAI SDK 接入说明](https://aihubmix.com/apps/openai-python)。其他兼容服务也可以使用，需填写该服务支持的模型标识。如果模型服务不支持 `deepseek-flash`，同时调整 `frontend/src/components/chat/ChatMain.vue` 中的 `availableModels`。

普通问答、知识库问答和图谱问答的在线生成均需要可用的模型服务。

`frontend/.env` 默认内容为：

```dotenv
VITE_APP_BASE_URL=http://127.0.0.1:9988/v1/api
```

前端环境变量会进入浏览器，API Key 只放在后端环境变量里。

### 2.3 使用 Docker Compose 启动数据库

启动 Docker Desktop，确认未运行其他占用 3306、19530、9091、7474、7687 端口的服务。已有数据库服务时可直接使用其连接参数。

在项目根目录运行：

```powershell
docker compose --env-file backend/.env up -d
docker compose --env-file backend/.env ps
```

根目录的 [compose.yaml](compose.yaml) 会自动启动以下服务，并使用 Docker 命名卷保存数据库。

| 服务 | 版本 | 本机地址 |
| --- | --- | --- |
| MySQL | 8.0.31 | 127.0.0.1:3306 |
| Milvus Standalone | 2.4.4 | 127.0.0.1:19530 |
| Neo4j | 5.26.34 | 127.0.0.1:7474（浏览器）、7687（Bolt） |
| etcd、MinIO | Milvus 配套版本 | Compose 内部网络 |

等待 MySQL、Milvus 服务显示 healthy，并确认可以打开 Neo4j Browser。首次下载 Docker 镜像可能需要几分钟。Neo4j 地址为 [http://127.0.0.1:7474](http://127.0.0.1:7474)。

配置文件中的 MySQL 普通应用用户和数据库、Neo4j 登录密码仅在空数据卷首次初始化时生效。已有数据卷时须使用对应的现有账户。不要在已有开发库上盲目重复创建容器。

### 2.4 安装后端依赖

打开一个终端，进入 `backend`：

```powershell
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Linux/macOS：

```bash
cd backend
python3.12 -m venv venv
./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -r requirements.txt
```

后续所有后端命令都从 `backend` 目录运行。使用 Linux/macOS 时，将示例中的 `.\venv\Scripts\python.exe` 替换为 `./venv/bin/python`。

### 2.5 初始化 MySQL 并构建公共知识库

首先完成数据库迁移：

```powershell
.\venv\Scripts\python.exe -m core.databases.migrate_agent
```

向量化使用本地 `BAAI/bge-base-zh-v1.5` 模型，首次运行时需要下载。若采用默认的 `RAG_BUILD_DENSE=true`，先执行：

```powershell
.\venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-base-zh-v1.5')"
```

模型默认缓存于当前用户的 Hugging Face 缓存目录。后端入库时使用本地缓存，因此首次下载必须完成。若网络暂时无法下载，可先设置 `RAG_BUILD_DENSE=false` 和 `RETRIEVER_MODE=lexical`，使用关键词模式即可体验；后续下载模型并恢复 true，再运行入库命令构建向量。

检查并导入公共资料：

```powershell
.\venv\Scripts\python.exe -m services.knowledgebase.ingest --dry-run
.\venv\Scripts\python.exe -m services.knowledgebase.ingest --rebuild-dense
```

默认导入 `backend/resources/knowledgebase/中国国家博物馆_RAG初始语料.txt`，按 `【类别】标题` 切分为 923 个片段，每个片段保留正文和来源元数据。导入成功后替换旧公共测试文档 `故宫国博.txt`。`--rebuild-dense` 同时补建当前集合中其他已就绪文档的缺失向量。正式入库后的状态为 `ready`，使用向量入库时会看到 `dense_ready=True`。更换 Embedding 模型时使用新的集合名称和对应的向量维度，并重新执行入库命令。

### 2.6 初始化 Neo4j 样例知识图谱

仅使用普通问答和知识库问答时，可以跳过此步骤。新部署的 Neo4j 默认没有文物数据，若需体验知识图谱问答，可将项目附带的公开 CSV 导入空图数据库。

打开 [Neo4j Browser](http://127.0.0.1:7474)，使用 `neo4j` 及自己配置的 `NEO4J_PASSWORD` 登录。Compose 已将 `british-museum.csv` 挂载到导入目录。复制以下 Cypher 并执行：

```cypher
LOAD CSV WITH HEADERS FROM 'file:///british-museum.csv' AS row
WITH row, linenumber() AS sourceRow
MERGE (m:Museum {museum_name: '大英博物馆 (British Museum)'})
MERGE (r:CulturalRelic {source: 'british-museum.csv', source_row: sourceRow})
SET r.name = coalesce(row.name, ''),
    r.dynasty = coalesce(row.dynasty, ''),
    r.type = coalesce(row.type, ''),
    r.description = coalesce(row.description, ''),
    r.author = coalesce(row.Author, ''),
    r.size = coalesce(row.size, ''),
    r.material_name = coalesce(row.materials, ''),
    r.matrials = coalesce(row.materials, ''),
    r.entry_time = coalesce(row.entry_time, '')
MERGE (r)-[:所在博物馆]->(m)
FOREACH (ignored IN CASE
  WHEN coalesce(row.`图片URL`, '') STARTS WITH 'http' THEN [1] ELSE [] END |
  MERGE (i:Image {img_url: row.`图片URL`})
  SET i.description = coalesce(row.name, '')
  MERGE (r)-[:HAS_IMAGE]->(i)
)
```

导入后查询记录数（应为 1421）：

```cypher
MATCH (r:CulturalRelic {source: 'british-museum.csv'})
RETURN count(r) AS imported_count
```

### 导入普林斯顿和哈佛馆藏

完成大英博物馆样例导入后，在项目根目录执行以下命令，将 `backend/resources/knowledgegraph/` 中的中文馆藏 CSV 导入当前配置的 Neo4j 数据库。

```powershell
.\backend\venv\Scripts\python.exe backend/import_museum_graph.py
```

数据来自 [KnowledgeGraph 仓库的翻译后馆藏资料](https://github.com/BUCT-CS2201/KnowledgeGraph/tree/cd074e5fb7433f1dc7924ba9b87be0ec2b7ae3a3/各博物馆翻译后结果)。脚本将导入普林斯顿大学艺术博物馆的 2173 条记录及哈佛艺术博物馆去重后的 4173 条记录。脚本根据完整 CSV 记录生成稳定的 `source_key`，支持重复执行，保留已有大英博物馆数据。

三馆数据完整导入后，可使用以下查询验证各馆藏量，总计应为 7767 件文物。

```cypher
MATCH (r:CulturalRelic)-[:所在博物馆]->(m:Museum)
RETURN m.museum_name AS museum, count(DISTINCT r) AS relics
ORDER BY relics DESC
```

### 2.7 启动后端

保持 Docker 数据库运行，在 `backend` 目录启动：

```powershell
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 9988
```

打开 [http://127.0.0.1:9988/docs](http://127.0.0.1:9988/docs)，可以查看 FastAPI Swagger 接口文档。

### 2.8 启动前端

另开一个终端，从项目根目录执行：

```powershell
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

浏览器访问 [http://127.0.0.1:5173](http://127.0.0.1:5173)。首次使用须注册本地账号，手机号及身份证字段请使用仅用于本地演示的模拟信息。

## 3. 使用示例

1. 登录后进入左侧「知识库管理」，查看已导入的「国博公共资料库」，也可创建个人知识库并上传资料。
2. 在「知识库问答」中选择国博公共资料库，提问“司母戊鼎有多重？”。使用在线模型时可得到基于资料的回答。
3. 点击执行过程查看工具调用状态与检索资料。
4. 提问“司母戊鼎有多重，明天还能预约几张票？”可体验复合检索及缺少资料时的回答。
5. 导入 Neo4j 样例图谱后，在「知识图谱问答」提问“大英博物馆收藏了哪些明代瓷器？”。
6. 个人知识库支持 TXT、Markdown、PDF、DOCX，单文件最大 2 MB。扫描版 PDF 需要先进行 OCR。使用在线模型时，发送个人资料片段前需明确同意。

原有文档问答会话可通过历史会话查阅回答和引用。新的文档资料统一通过知识库管理上传。

默认管理员维护公共知识库。普通用户注册后可自行创建个人库。公共库的初始导入使用上文的本地命令。

## 4. 检索配置与算法实验

修改 `backend/.env` 后重启后端。

| 配置 | 说明 |
| --- | --- |
| `RETRIEVER_MODE=lexical` | 默认 BM25 + 馆方术语扩展及问题拆分 |
| `RETRIEVER_MODE=dense` | Milvus 向量检索，需要已构建的向量索引 |
| `RETRIEVER_MODE=hybrid` | BM25 与 Milvus 向量检索，采用 RRF 融合排名 |
| `RAG_BUILD_DENSE=true` | 在入库时构建向量索引，即使当前使用关键词模式 |
| `RAG_RERANK_MODEL=` | 留空关闭重排，填写本地 CrossEncoder 模型目录即可启用 |

如需启用重排，可以下载已验证的多语言模型至 `backend/data/reranker_mmarco`：

```powershell
.\venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('cross-encoder/mmarco-mMiniLMv2-L12-H384-v1', local_dir='data/reranker_mmarco', allow_patterns=['config.json','model.safetensors','sentencepiece.bpe.model','special_tokens_map.json','tokenizer.json','tokenizer_config.json'])"
```

设置 `RAG_RERANK_MODEL=data/reranker_mmarco` 后重启。该模型权重约 470 MB，可根据实验需求启用。

算法独立实验仍可使用 Milvus Lite。设置 `RAG_MILVUS_URI` 为独立本地文件路径，例如 `data/rag_m2.db`，并确保其向量索引和 MySQL 中的有效片段对应。首次切换存储后需要重建索引。

在 `backend` 目录运行检索对照：

```powershell
.\venv\Scripts\python.exe test/rag_recall/compare.py --mode lexical
.\venv\Scripts\python.exe test/rag_recall/compare.py --mode dense
.\venv\Scripts\python.exe test/rag_recall/compare.py --mode hybrid --split --expand
.\venv\Scripts\python.exe test/rag_recall/compare.py --mode lexical --split --expand
.\venv\Scripts\python.exe test/rag_recall/compare.py --mode hybrid --rerank-model data/reranker_mmarco
```

上面的命令沿用 `backend/test/rag_recall/故宫国博.txt` 中的旧 100 条样本及其 30 道开发题。新国博语料评测使用 `--source resources/knowledgebase/中国国家博物馆_RAG初始语料.txt --cases test/rag_recall/nmc_cases.json`，并为 BGE 增加 `--embedding-model BAAI/bge-base-zh-v1.5 --dimension 768 --query-prefix '为这个句子生成表示以用于检索相关文章：' --index-type FLAT --candidate-k 20 --rerank-k 20`。`--mode` 可重复指定以共用实验集合，`--reuse-index` 可复用已经核验的实验向量。实验输出位于本地 `backend/reports/`。新语料默认采用混合检索，重排序可按需求启用。开发集表现不代表真实用户问题的准确率。

## 5. 常用检查和故障排查

| 现象 | 检查项 |
| --- | --- |
| 后端启动失败 | 确认在 `backend` 目录运行、`.env` 已创建、依赖已安装、MySQL 正常。首次运行必须完成迁移 |
| Docker 容器启动失败 | 使用 `docker compose --env-file backend/.env ps` 查看服务状态，检查端口冲突和 Docker 磁盘空间 |
| 文档入库失败 | 检查 Milvus 是否 healthy，以及 multilingual MiniLM 是否已缓存；若不需要向量，暂时关闭 `RAG_BUILD_DENSE` |
| 模型无法回答 | 检查服务商的 Base URL、API Key、模型标识和账户可用额度 |
| Agent 工具调用格式不兼容 | 确认供应商支持工具调用，必要时设置 `AGENT_DECISION_MODE=json` |
| 前端请求失败 | 检查 `frontend/.env` 的 API 地址包含 `/v1/api`，确认后端位于 9988 端口 |
| 知识图谱查询为空 | 确认已导入 CSV，检查 Neo4j 中的 `CulturalRelic` 和 `Museum` 节点 |
| 修改环境配置后未生效 | 重启后端或 Vite 开发服务器；Docker 数据库已有数据卷时需使用原登录凭据 |

运行后端离线单测：

```powershell
cd backend
.\venv\Scripts\python.exe -m unittest discover -s test
```

MySQL 集成测试会创建、迁移并清理独立的临时数据库，需单独使用具有建库/删库权限的本地开发数据库账号：

```powershell
.\venv\Scripts\python.exe -m unittest discover -s integration
```

另在 `frontend` 运行：

```powershell
npm test
npm run build
```

停止项目时，在前端和后端终端按 Ctrl+C，再于项目根目录执行：

```powershell
docker compose --env-file backend/.env stop
```

Docker 命名卷会继续保存数据。再次开发时启动数据库，再分别启动前后端。

## 6. 项目目录

```text
KnowledgeQuery/
├── compose.yaml                    # 本机数据库 Docker Compose
├── backend/
│   ├── .env.example                # 后端环境变量模板
│   ├── api/                        # FastAPI 路由
│   ├── core/                       # 数据库、认证、模型、Agent 和检索实现
│   ├── services/                   # 业务逻辑和知识库入库服务
│   ├── resources/knowledgebase/    # 公共知识库初始语料
│   ├── resources/knowledgegraph/   # 普林斯顿与哈佛馆藏 CSV
│   ├── import_museum_graph.py       # 馆藏知识图谱导入脚本
│   ├── test/                       # 单测及 RAG、知识图谱实验
│   │   └── rag_recall/             # RAG 评测脚本、旧评测语料及题集
│   ├── integration/                # 数据库集成测试
│   ├── main.py
│   └── requirements.txt
├── frontend/
│   ├── .env.example                # 前端接口地址模板
│   ├── src/
│   ├── package.json
│   └── package-lock.json
├── algorithm/
│   └── Demo_Graph_v2/              # 历史知识图谱实验
└── british-museum.csv               # 大英博物馆样例数据
```

## 7. 分享源码与本地数据

给他人分发时，分享当前源码、依赖清单、Docker Compose、公开样本和两份 `.env.example`。实际 `.env`、API Key、Git 历史、本地数据库与 Docker 数据卷、模型缓存、私有文档、聊天历史、测试报告、虚拟环境及 `node_modules` 应留在原开发环境中。

仅打包已审查并提交的当前源码时，可在项目根目录执行：

```powershell
git archive --format=zip --prefix=KnowledgeQuery/ --output=KnowledgeQuery-source.zip HEAD
```

此命令使用当前提交的文件，运行前应先确认最新 README、环境模板和 Compose 配置已提交。接收者按照第 2 节重新配置即可建立独立环境。

本项目定位为本地开发及展示。现阶段的注册包含模拟手机号和身份证字段，密码存储及图谱查询机制尚未达到面向公众正式部署的安全要求，请使用测试账号和非敏感资料，并保持数据库与后端的本机监听设置。
