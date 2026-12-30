import unittest
from unittest.mock import AsyncMock, Mock

from neo4j import READ_ACCESS

from core.llm.rag.knowledge_graph import KnowledgeGraph, UnsafeCypher, validate_read_query


class GraphReadOnlyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.graph = KnowledgeGraph.__new__(KnowledgeGraph)
        self.graph.driver = Mock()

    async def test_unsafe_statements_never_open_session(self):
        for query in (
            'MATCH (n) DETACH DELETE n', 'CREATE (n)', 'MERGE (n)', 'SET n.x = 1',
            'MATCH (n) seT n.x = 1 RETURN n', 'MATCH (n) REMOVE n.x RETURN n',
            'MATCH (n) /* comment */ DELETE n', 'MATCH (n) // comment\n MERGE (m) RETURN n',
            'WITH 1 AS x CREATE (n)', 'WITH 1 AS x INSERT (n)',
            'MATCH (n) FOREACH (x IN [n] | SET x.a = 1)',
            'LOAD CSV FROM "file.csv" AS row RETURN row', 'DROP INDEX idx',
            'CALL dbms.components()', 'MATCH (n) CALL apoc.help("test") RETURN n',
            'MATCH (n) RETURN n; CREATE (m)', "MATCH (n) RETURN 'unterminated", 'RETURN 1 /*',
            'SHOW DATABASES', 'ALTER DATABASE test SET ACCESS READ WRITE',
        ):
            with self.subTest(query=query):
                with self.assertRaises(UnsafeCypher):
                    await self.graph.execute_query(query)
        self.graph.driver.session.assert_not_called()

    def test_keywords_in_data_comments_and_longer_names(self):
        for query in (
            'MATCH (n) RETURN n.created_at, n.offset, n.reset, n.deleted_at',
            '/* CREATE */ OPTIONAL MATCH (n) RETURN n.`SET`; // DELETE',
            """MATCH (n) WHERE n.name = 'CREATE // MERGE' RETURN n""",
            """MATCH (n) WHERE n.name = "DROP /* DELETE */" RETURN n""",
            r"""MATCH (n) WHERE n.name = 'it\'s SET' RETURN n""",
            '// "SET"\nMATCH (n) RETURN n.name, count(n) LIMIT 1',
            'WITH 1 AS x RETURN x', 'UNWIND [1,2] AS n RETURN n',
        ):
            with self.subTest(query=query):
                validate_read_query(query)

    async def test_read_transaction_materializes_rows_and_graph(self):
        tx = AsyncMock()
        tx.run.return_value.data.return_value = [{'name': '青花瓷算盘架'}]
        session = AsyncMock()

        async def execute_read(callback):
            self.assertEqual(callback.timeout, 15.0)
            return await callback(tx)

        session.execute_read.side_effect = execute_read
        context = AsyncMock()
        context.__aenter__.return_value = session
        self.graph.driver.session.return_value = context

        query = 'MATCH (n:CulturalRelic) RETURN n LIMIT 1'
        result = await self.graph.execute_query(query)
        self.graph.driver.session.assert_called_once_with(default_access_mode=READ_ACCESS)
        session.execute_read.assert_awaited_once()
        session.run.assert_not_called()
        tx.run.assert_awaited_once_with(query)
        self.assertEqual(result, [{'name': '青花瓷算盘架'}])
        self.assertIs(result.graph, tx.run.return_value.graph.return_value)
