from typing import List, Dict, Any
import json
from .prompts import CYPHER_GENERATION_SYSTEM_PROMPT
import logging

logger = logging.getLogger(__name__)

class CypherGenerator:
    def __init__(self, llm_client):
        self.llm_client = llm_client
        
    async def generate_cypher(self, question: str) -> str:
        """
        使用大语言模型生成Cypher查询语句
        
        Args:
            question: 用户的问题
            
        Returns:
            str: 生成的Cypher查询语句
        """
        # 添加一些示例查询来帮助模型理解
        examples = """
示例查询：
1. 普林斯顿大学艺术博物馆收藏了哪些明代文物（未指定条数，展示总数及最多 20 件）：
MATCH (r:CulturalRelic)-[rel:所在博物馆]->(m:Museum)
WHERE (m.museum_name CONTAINS '普林斯顿' OR toLower(m.museum_name) CONTAINS 'princeton')
  AND (r.dynasty CONTAINS '明朝' OR r.dynasty CONTAINS '明代')
WITH r, rel, m ORDER BY r.name
WITH collect({relic: r, relation: rel, museum: m}) AS matches
UNWIND matches AS item
RETURN item.relic AS r, item.relation AS rel, item.museum AS m,
       size(matches) AS total_count LIMIT 20

2. 某文物的基本信息：
MATCH (r:CulturalRelic) WHERE r.name = '镂空模纹壶' 
RETURN r

3. 某文物的朝代/年代：
MATCH (r:CulturalRelic) WHERE r.name = '镂空模纹壶' 
RETURN r

4. 某文物的材质：
MATCH (r:CulturalRelic) WHERE r.name = '镂空模纹壶' 
RETURN r

5. 某文物的尺寸：
MATCH (r:CulturalRelic) WHERE r.name = '镂空模纹壶' 
RETURN r

6. 某文物的作者：
MATCH (r:CulturalRelic) WHERE r.name = '镂空模纹壶' 
RETURN r

7. 某文物收藏于哪个博物馆：
MATCH (r:CulturalRelic)-[rel:所在博物馆]->(m:Museum)
WHERE r.name = '镂空模纹壶'
RETURN r, rel, m

8. 某博物馆的简介：
MATCH (m:Museum) 
WHERE toLower(m.museum_name) CONTAINS toLower('大英博物馆')
   OR toLower(m.museum_name) CONTAINS toLower('British Museum')
   OR toLower(m.museum_name) CONTAINS toLower('大英')
RETURN m

9. 某朝代的所有文物：
MATCH (r:CulturalRelic) 
WHERE r.dynasty = '清代'
RETURN r

10. 某类型的所有文物：
MATCH (r:CulturalRelic) 
WHERE r.type = '木版画'
RETURN r

11. 某材质的所有文物：
MATCH (r:CulturalRelic) 
WHERE r.material_name = '瓷器'
   OR r.matrials = '瓷器'
RETURN r

12. 某博物馆的所有文物（带博物馆信息）：
MATCH (r:CulturalRelic)-[rel:所在博物馆]->(m:Museum)
WHERE toLower(m.museum_name) CONTAINS toLower('大英博物馆')
   OR toLower(m.museum_name) CONTAINS toLower('British Museum')
   OR toLower(m.museum_name) CONTAINS toLower('大英')
RETURN r, rel, m

13. 某文物的图片：
MATCH (r:CulturalRelic)-[rel:HAS_IMAGE]->(img:Image)
WHERE r.name = '镂空模纹壶'
RETURN r, rel, img

14. 某博物馆某朝代的馆藏数量：
MATCH (r:CulturalRelic)-[:所在博物馆]->(m:Museum)
WHERE m.museum_name CONTAINS '普林斯顿'
  AND (r.dynasty CONTAINS '明朝' OR r.dynasty CONTAINS '明代')
RETURN count(DISTINCT r) AS total_count

15. 某博物馆指定数量的文物（例如列出 10 件明代文物）：
MATCH (r:CulturalRelic)-[rel:所在博物馆]->(m:Museum)
WHERE m.museum_name CONTAINS '普林斯顿'
  AND (r.dynasty CONTAINS '明朝' OR r.dynasty CONTAINS '明代')
RETURN r, rel, m ORDER BY r.name LIMIT 10
"""
        
        messages = [
            {"role": "system", "content": CYPHER_GENERATION_SYSTEM_PROMPT + examples +
             "对于按时代、材质或器类列举藏品，请一并匹配并返回所在博物馆及关系 r, rel, m，便于核验来源。"
             "陶瓷可在名称、类型、材质和描述中按包含陶或瓷匹配。朝代需兼顾唐、唐代、唐朝等名称变体。"
             "整个问题只生成一条只读查询，多个器类用 OR 合并。"},
            {"role": "user", "content": f"请为以下问题生成Cypher查询语句：\n{question}"}
        ]
        
        try:
            if hasattr(self.llm_client, 'async_client'):
                client = self.llm_client.async_client.with_options(max_retries=0, timeout=25)
                result = await client.chat.completions.create(
                    model=self.llm_client.model, messages=messages, temperature=0,
                    extra_body={'thinking': {'type': 'disabled'}})
                response = result.choices[0].message.content
            else:
                response = await self.llm_client.get_response(messages)
            # 提取反引号中的内容
            if "```" in response:
                response = response.split("```")[1].strip()
                first_line, _, code = response.partition('\n')
                if first_line.strip().lower() == 'cypher':
                    response = code.strip()
            logger.info(f"生成的Cypher查询: {response}")
            return response.strip()
        except Exception as e:
            logger.error(f"生成Cypher查询失败: {str(e)}")
            raise Exception(f"生成Cypher查询失败: {str(e)}")
