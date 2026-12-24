"""Import translated Princeton and Harvard collection records into Neo4j."""

import csv
import hashlib
import json
import os
from pathlib import Path

from dotenv import dotenv_values
from neo4j import GraphDatabase


BACKEND = Path(__file__).resolve().parent
DATA_DIR = BACKEND / "resources" / "knowledgegraph"
SOURCE_URL = (
    "https://github.com/BUCT-CS2201/KnowledgeGraph/blob/"
    "cd074e5fb7433f1dc7924ba9b87be0ec2b7ae3a3/各博物馆翻译后结果/"
)
FIELDS = (
    "name", "dynasty", "type", "description", "entry_time",
    "Author", "size", "materials", "图片URL", "museum_id",
)
MUSEUMS = (
    ("2", "普林斯顿大学艺术博物馆 (Princeton University Art Museum)",
     "buct-princeton-museum", ("2号博物馆汇总文件.csv",)),
    ("3", "哈佛艺术博物馆 (Harvard Art Museums)", "buct-harvard-museum",
     ("17号博物馆1-30.csv", "17号博物馆31-52.csv", "17号博物馆53-61.csv")),
)

IMPORT_QUERY = """
MERGE (m:Museum {museum_name: $museum_name})
SET m.museum_id = $museum_id
WITH m
UNWIND $rows AS row
MERGE (r:CulturalRelic {source_key: row.source_key})
SET r.name = row.name,
    r.dynasty = row.dynasty,
    r.type = row.type,
    r.description = row.description,
    r.entry_time = row.entry_time,
    r.author = row.author,
    r.size = row.size,
    r.material_name = row.materials,
    r.matrials = row.materials,
    r.source = row.source,
    r.source_row = row.source_row
MERGE (r)-[:所在博物馆]->(m)
FOREACH (url IN CASE WHEN row.image_url STARTS WITH 'http' THEN [row.image_url] ELSE [] END |
    MERGE (i:Image {img_url: url})
    MERGE (r)-[:HAS_IMAGE]->(i)
)
"""


def load_collection(museum_id, source_prefix, filenames):
    records = {}
    raw_count = 0
    for filename in filenames:
        with (DATA_DIR / filename).open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            if set(reader.fieldnames or ()) != set(FIELDS):
                raise ValueError(f"Unexpected CSV columns in {filename}")
            for row_number, row in enumerate(reader, start=2):
                raw_count += 1
                if row["museum_id"] != museum_id or not row["name"].strip():
                    raise ValueError(f"Invalid museum ID or name in {filename}:{row_number}")
                # Hash the complete row in a fixed field order across all source files.
                content = json.dumps([row[field] for field in FIELDS], ensure_ascii=False)
                digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
                source_key = f"{source_prefix}:{digest}"
                records.setdefault(source_key, {
                    "source_key": source_key,
                    "name": row["name"],
                    "dynasty": row["dynasty"],
                    "type": row["type"],
                    "description": row["description"],
                    "entry_time": row["entry_time"],
                    "author": row["Author"],
                    "size": row["size"],
                    "materials": row["materials"],
                    "image_url": row["图片URL"],
                    "source": SOURCE_URL + filename,
                    "source_row": row_number,
                })
    return list(records.values()), raw_count


def import_collections(transaction, collections):
    summaries = []
    for museum_id, museum_name, rows in collections:
        summary = transaction.run(
            IMPORT_QUERY, museum_id=int(museum_id), museum_name=museum_name, rows=rows
        ).consume()
        summaries.append((museum_name, summary.counters.nodes_created,
                          summary.counters.relationships_created))
    return summaries


def main():
    collections = []
    for museum_id, museum_name, source_prefix, filenames in MUSEUMS:
        rows, raw_count = load_collection(museum_id, source_prefix, filenames)
        print(f"{museum_name}: {raw_count} records, {len(rows)} unique records", flush=True)
        collections.append((museum_id, museum_name, rows))

    settings = {**dotenv_values(BACKEND / ".env"), **os.environ}
    with GraphDatabase.driver(
        settings["NEO4J_URI"], auth=(settings["NEO4J_USERNAME"], settings["NEO4J_PASSWORD"])
    ) as driver:
        driver.verify_connectivity()
        with driver.session() as session:
            summaries = session.execute_write(import_collections, collections)
    for museum_name, nodes, relationships in summaries:
        print(f"{museum_name}: {nodes} nodes and {relationships} relationships created")


if __name__ == "__main__":
    main()
