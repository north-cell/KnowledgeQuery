import asyncio
from urllib.parse import urlsplit
from typing import List, Dict, Any
from neo4j import AsyncGraphDatabase, READ_ACCESS, unit_of_work
from neo4j.exceptions import ServiceUnavailable, AuthError, ClientError
import json
from config.config_info import settings
import logging
import re
import math

logger = logging.getLogger(__name__)

TRUSTED_IMAGE_HOSTS = frozenset({
    'media.britishmuseum.org', 'media.artmuseum.princeton.edu', 'nrs.hvrd.art',
})
IMAGE_TIMEOUT = 3.0
IMAGE_QUERY = """
MATCH (r:CulturalRelic)-[:HAS_IMAGE]->(i:Image)
WHERE elementId(r) IN $ids AND i.img_url IS NOT NULL
RETURN elementId(r) AS rid, collect(DISTINCT i.img_url) AS urls
"""


def is_trusted_image_url(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 400 or re.search(r'[\x00-\x20\\]', value):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme == 'https' and parsed.hostname in TRUSTED_IMAGE_HOSTS
                and parsed.username is None and parsed.password is None
                and parsed.port in (None, 443)):
            return value
    except ValueError:
        pass
    return None


class UnsafeCypher(ValueError):
    """The model produced a statement outside the supported read-only subset."""


# Match comments, quoted literals and escaped identifiers in one pass: a // in
# a string is data, and a quote in a comment must not hide the next clause.
_NON_CODE = re.compile(
    r"""//[^\r\n\u2028\u2029]*|/\*.*?\*/|'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:``|[^`])*`""",
    re.DOTALL,
)
_FORBIDDEN = re.compile(
    r'\b(?:CREATE|INSERT|MERGE|DELETE|DETACH|NODETACH|SET|REMOVE|DROP|FOREACH|LOAD|CALL|'
    r'ALTER|RENAME|GRANT|DENY|REVOKE|SHOW|TERMINATE|START|STOP|USE|ENABLE|DISABLE|'
    r'DEALLOCATE|REALLOCATE|APOC|DBMS)\b', re.IGNORECASE,
)


def validate_read_query(query: str):
    if len(query) > 2000:
        raise UnsafeCypher("图谱查询过长，请简化问题")
    # Reject ambiguous escapes before tokenization, and fail closed on
    # unterminated quotes/comments or more than one statement.
    if re.search(r'\\[uU]', query):
        raise UnsafeCypher('仅支持只读图谱查询')
    code = _NON_CODE.sub(' ', query).strip().removesuffix(';')
    if (not re.match(r'(?:MATCH|OPTIONAL\s+MATCH|WITH|UNWIND|RETURN)\b', code, re.IGNORECASE)
            or re.search(r"""['"`;\\]|/\*|\*/""", code) or _FORBIDDEN.search(code)):
        raise UnsafeCypher('仅支持只读图谱查询')


class QueryResults(list):
    """Keep the existing record-list interface and Neo4j's hydrated graph."""
    def __init__(self, records, graph):
        super().__init__(records)
        self.graph = graph


def json_value(value):
    if isinstance(value, dict):
        return {key: json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def query_preview(results):
    rows = results or []
    preview = dict(rows=json_value(rows[:30]), row_count=len(rows), nodes=[], relationships=[],
                   node_count=0, relationship_count=0, truncated=False)
    graph = getattr(results, 'graph', None)
    if graph is None:
        return preview
    nodes = list(graph.nodes)
    relationships = list(graph.relationships)
    preview['node_count'] = len(nodes)
    preview['relationship_count'] = len(relationships)
    preview['nodes'] = [dict(id=node.element_id, labels=sorted(node.labels),
                             properties=json_value(dict(node))) for node in nodes[:30]]
    ids = {node['id'] for node in preview['nodes']}
    preview['relationships'] = [dict(id=rel.element_id, type=rel.type,
                                     source=rel.start_node.element_id, target=rel.end_node.element_id,
                                     properties=json_value(dict(rel)))
                                for rel in relationships
                                if rel.start_node is not None and rel.end_node is not None
                                and rel.start_node.element_id in ids and rel.end_node.element_id in ids][:60]
    return preview


class KnowledgeGraph:
    def __init__(self):
        self.driver = None
        self._connect()
        
    def _connect(self):
        """建立数据库连接"""
        try:
            self.driver = AsyncGraphDatabase.driver(
                settings.NEO4J_URI,
                auth=(settings.NEO4J_USERNAME, settings.NEO4J_PASSWORD),
                max_connection_lifetime=settings.NEO4J_MAX_CONNECTION_LIFETIME,
                max_connection_pool_size=settings.NEO4J_MAX_CONNECTION_POOL_SIZE,
                connection_timeout=settings.NEO4J_CONNECTION_TIMEOUT
            )
            logger.info(f"成功连接到Neo4j数据库: {settings.NEO4J_URI}")
        except ServiceUnavailable as e:
            logger.error(f"Neo4j服务不可用: {str(e)}")
            raise Exception("Neo4j数据库服务未启动或无法访问，请确保数据库服务正在运行。")
        except AuthError as e:
            logger.error(f"Neo4j认证失败: {str(e)}")
            raise Exception("Neo4j数据库认证失败，请检查用户名和密码。")
        except Exception as e:
            logger.error(f"连接Neo4j数据库失败: {str(e)}")
            raise Exception(f"无法连接到Neo4j数据库: {str(e)}")
        
    async def close(self):
        """关闭数据库连接"""
        if self.driver:
            await self.driver.close()
            logger.info("Neo4j数据库连接已关闭")
        
    async def enrich_preview_images(self, preview: dict) -> dict:
        """Attach trusted thumbnails without changing the preview topology."""
        @unit_of_work(timeout=IMAGE_TIMEOUT)
        async def read(tx):
            result = await tx.run(IMAGE_QUERY, ids=list(missing))
            return await result.data()

        async def query():
            async with self.driver.session(default_access_mode=READ_ACCESS) as session:
                return await session.execute_read(read)

        try:
            missing = {node['id']: node for node in preview.get('nodes', [])[:30]
                       if 'CulturalRelic' in node.get('labels', [])
                       and not is_trusted_image_url(node.get('properties', {}).get('img_url'))}
            if not missing:
                return preview
            rows = await asyncio.wait_for(query(), timeout=IMAGE_TIMEOUT)
            updates = {}
            for row in rows:
                if row['rid'] in missing:
                    for url in row['urls']:
                        if is_trusted_image_url(url):
                            updates[row['rid']] = url
                            break
            for rid, url in updates.items():
                missing[rid].setdefault('properties', {})['img_url'] = url
        except Exception as exc:
            logger.warning('图谱缩略图补查失败 (%s)', type(exc).__name__)
        return preview

    async def execute_query(self, cypher_query: str) -> List[Dict[str, Any]]:
        """
        执行Cypher查询并返回结果
        
        Args:
            cypher_query: Cypher查询语句
            
        Returns:
            List[Dict[str, Any]]: 查询结果
        """
        validate_read_query(cypher_query)
        if not self.driver:
            self._connect()

        @unit_of_work(timeout=15.0)
        async def read(tx):
            result = await tx.run(cypher_query)
            graph = await result.graph()
            records = await result.data()
            return QueryResults(records, graph)

        try:
            async with self.driver.session(default_access_mode=READ_ACCESS) as session:
                return await session.execute_read(read)
        except ServiceUnavailable as e:
            logger.error(f"Neo4j服务不可用: {str(e)}")
            raise Exception("Neo4j数据库服务未启动或无法访问，请确保数据库服务正在运行。")
        except ClientError as e:
            logger.error(f"Cypher查询语法错误: {str(e)}")
            raise Exception(f"查询语句有误: {str(e)}")
        except Exception as e:
            logger.error(f"执行Cypher查询失败: {str(e)}")
            raise Exception(f"执行查询时出错: {str(e)}")
            
    async def format_results(self, results: List[Dict[str, Any]]) -> str:
        """
        将查询结果格式化为易读的文本
        
        Args:
            results: 查询结果列表
            
        Returns:
            str: 格式化后的文本
        """
        if not results:
            return "None"
            
        try:
            formatted_text = []
            for record in results:
                # 将每个记录转换为易读的文本
                record_text = []
                for key, value in record.items():
                    if value is None:
                        value = "None"
                    elif isinstance(value, dict):
                        value = json.dumps(value, ensure_ascii=False)
                    record_text.append(f"{key}: {value}")
                formatted_text.append(" | ".join(record_text))
                
            return "\n".join(formatted_text)
        except Exception as e:
            logger.error(f"格式化查询结果失败: {str(e)}")
            return str(results)  # 如果格式化失败，返回原始结果
