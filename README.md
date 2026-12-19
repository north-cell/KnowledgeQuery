

# 👾 KnowledgeQuery — 知识问答子系统

## 🚀 项目介绍 (Project Overview)

KnowledgeQuery 是一个融合多模式的博物馆智能问答助手，旨在运用前沿人工智能技术，为博物馆参观者及研究人员提供一个高效、精准、友好的知识获取与智能交互平台。本系统成功实现了基础聊天、知识库问答 (RAG)、知识图谱问答和文档问答四种模式，以满足不同场景下的用户需求，并支持流畅的实时交互体验。

## 文档问答（Agent）

在隔离开发环境中使用模拟账户。沿用 `backend/.env` 的 MySQL、JWT 和模型配置，先备份开发库。使用 MySQL 8、InnoDB 和 utf8mb4。以下命令从项目根目录开始，在 PowerShell 中执行。

```powershell
cd backend
.\venv\Scripts\python.exe -m core.databases.migrate_agent
.\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 9988
```

另开终端，在 `frontend` 设置 `VITE_APP_BASE_URL=http://127.0.0.1:9988/v1/api` 并运行 `npm run dev`。登录后点击「文档问答」，选择本会话的文件并上传，再根据文件内容提问。点击引用按钮可查看文件名、文字位置和原文片段，点击「执行过程」可回看检索与生成状态。Esc 关闭原文，停止会向服务端发送取消请求。每轮独立检索，追问时请写明主题。

- 每个会话最多 5 个文件，支持 TXT、Markdown、PDF 和 DOCX，单文件最大 10 MB，最多 300 页 PDF 或 30 万字符。扫描 PDF 需先 OCR。提取文本存入本会话的数据库记录，按账户隔离。移除文件后，新问题不再检索该文件，历史回答及其引用保留。在线模型只接收检索到的相关片段及问题。
- 默认单实例、单 worker。重启将遗留的排队或运行中请求标为失败。事件可续读 24 小时，过期后通过运行详情读取最终答案和引用。
- `AGENT_DEMO=true` 使用本地摘录演示，文档问答不请求外部模型。真实模式默认 `AGENT_DECISION_MODE=native`，若提供商不支持工具调用，可设置为 `json`。后端运行 `python -m core.agent.probe` 可用公开方鼎题检查模型能力，会产生模型调用。
- 迁移会检查旧表结构，登记版本并增加运行、证据、事件、会话文档表。回退时设置 `AGENT_ENABLED=false` 并重启，保留表和历史。开发来源由 `DEV_ORIGINS` 指定，多个来源用逗号分隔。未验证的密码重置和相关校验入口已停用。
- 后端离线回归用 `python -m unittest discover -s test`。在本机 MySQL 上另跑 `python -m unittest discover -s integration`，测试会创建并清理随机命名的独立数据库，需要建库和删库权限。
- 前端运行 `npm test` 和 `npm run build`。装有 playwright-core、Edge 和 Playwright FFmpeg 时，可运行 `node e2e/guide.cjs`，以模拟接口生成 `docs/agent-demo/` 下的截图与录屏。

## ✨ 核心功能 (Core Features)
- [x] 🧩 基础聊天模式
    *   与多种大语言模型直接进行开放式闲聊。
    *   支持上下文理解和多轮交互，提供连贯的对话体验。
    *   答案实时流式生成并逐步展示，支持 Markdown 格式化输出。
    *   后端采用并发处理能力，避免请求阻塞。

- [x] 📂  知识库问答
    *   基于配置的 Milvus 集合进行问答。上传个人文件使用「文档问答」。
    *   通过检索相关文本片段作为 LLM 的上下文，有效减少幻觉，使回答更忠实于原文。
    *   采用 Milvus 向量数据库和 HNSW 索引进行高效相似度检索。

- [x] 🌐 知识图谱问答
    *   利用构建的博物馆知识图谱（包含 17000+ 展品信息）进行深度查询与智能推理。
    *   将自然语言问题转换为 Cypher 查询语句，实现图谱的精准检索。
    *   结合图谱查询结果和 LLM 的理解能力，生成结构化、信息丰富的答案。

## 🛠️ 技术栈 (Technical Stack)

*   **前端 (Frontend)**: `Vue 3` - 构建现代化、响应式的用户交互界面。
*   **后端 (Backend)**: `FastAPI (Python)` - 提供高性能、异步的 API 服务，支持快速迭代。
*   **关系型数据库 (Relational Database)**: `MySQL` - 存储用户数据、会话历史等结构化信息。
*   **向量数据库 (Vector Database)**: `Milvus` - 高效存储与检索文本向量，支撑 RAG 功能。
*   **图数据库 (Graph Database)**: `Neo4j` - 构建和查询知识图谱，实现复杂关系分析。

## ⚙️ 快速开始 (Getting Started)

### 📦 后端启动 (Backend Setup)

1.  **克隆项目仓库 (Clone the repository):**
    
    
2.  **进入后端目录 (Navigate to the backend directory):**
    ```bash
    cd backend
    ```

3.  **创建并激活虚拟环境 (Create and activate a virtual environment):**
    ```bash
    python3 -m venv venv
    # Linux/macOS
    source venv/bin/activate
    # Windows (Command Prompt)
    venv\Scripts\activate
    # Windows (PowerShell)
    .\venv\Scripts\Activate.ps1
    ```

4.  **安装依赖 (Install dependencies):**
    ```bash
    pip install --upgrade pip
    pip install -r requirements.txt
    ```

5.  **配置 `.env` 文件 (Configure the `.env` file):**
    复制 `.env_copy` 文件并重命名为 `.env`：
    ```bash
    cp .env_copy .env
    ```
    然后使用文本编辑器（如 `vim` 或 `nano`）打开 `.env` 文件，根据您的环境配置以下变量：
    ```ini
    # 数据库配置 (Database Configuration)
    # 请确保MySQL、Milvus、Neo4j服务正在运行，并填写正确的连接信息
    MYSQL_IP=localhost
    MYSQL_PORT=3306
    MYSQL_BASE=knowledge_query_db # 您的数据库名称
    MYSQL_USER=root
    MYSQL_PASSWORD=your_mysql_password
    
    # JWT设置 (JWT Settings)
    SECRET_KEY=your_very_secret_key_for_jwt_signing # 请替换为随机且足够复杂的密钥
    
    # 大模型API配置 (LLM API Configuration)
    # 访问 AIHubMix 获取 API Key 和 Base URL
    AIHUBMIX_API_KEY=your_aihubmix_api_key
    AIHUBMIX_BASE_URL=https://api.aihubmix.com/v1
    AIHUBMIX_MODEL=gemini-2.5-flash-preview-04-17 # 默认模型，可在前端切换
    
    # Milvus配置 (Milvus Configuration)
    MILVUS_HOST=localhost
    MILVUS_PORT=19530
    MILVUS_DATABASE=default # 默认数据库
    MILVUS_COLLECTION=museum_knowledge # 知识库集合名称
    
    # Neo4j配置 (Neo4j Configuration)
    NEO4J_URI=bolt://localhost:7687
    NEO4J_USERNAME=neo4j
    NEO4J_PASSWORD=your_neo4j_password # 您的Neo4j密码
    NEO4J_MAX_CONNECTION_LIFETIME=300 # 连接生命周期 (秒)
    NEO4J_MAX_CONNECTION_POOL_SIZE=100 # 连接池大小
    NEO4J_CONNECTION_TIMEOUT=10 # 连接超时 (秒)
    ```

6.  **运行后端服务 (Run the backend service):**
    ```bash
    uvicorn main:app --reload --port 9988
    ```
    后端服务将在 `http://localhost:9988` 运行。

### 💻 前端部署 (Frontend Setup)

1.  **进入前端目录 (Navigate to the frontend directory):**
    ```bash
    cd frontend
    ```

2.  **安装依赖 (Install dependencies):**
    ```bash
    npm install
    ```
    **如果安装依赖时遇到问题，可以尝试以下步骤：**
    *   **检查 Node.js 和 npm 版本:** 确保它们符合项目要求 (推荐 Node.js v20+)。
        ```bash
        node --version
        npm --version
        ```
    *   **切换 npm 源 (Optional):** 如果下载速度慢或报错，可以尝试切换到国内镜像源：
        ```bash
        npm config set registry https://registry.npmmirror.com/
        npm install # 重新安装
        ```
    *   **清理缓存并重新安装 (Clean cache and reinstall):**
        *   **Windows PowerShell:**
            ```powershell
            Remove-Item -Recurse -Force node_modules
            Remove-Item package-lock.json
            npm cache clean --force
            npm install
            ```
        *   **Windows Command Prompt:**
            ```cmd
            rd /s /q node_modules
            del package-lock.json
            npm cache clean --force
            npm install
            ```
        *   **Linux/macOS:**
            ```bash
            rm -rf node_modules
            rm package-lock.json
            npm cache clean --force
            npm install
            ```

3.  **运行前端开发服务器 (Run the frontend development server):**
    ```bash
    npm run dev
    ```
    前端应用通常会在 `http://localhost:5173` 或类似端口启动。
