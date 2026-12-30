"""Run from backend with python -m core.databases.migrate_agent (MySQL)."""
from sqlalchemy import Column, Integer, inspect, select
from . import Base, engine, ChatMessage, ChatSession, User
from .agent import Run, RunGraph, Evidence, Event, Document
from .knowledge import KnowledgeBase, KnowledgeDocument, Chunk, RunKnowledge


class Version(Base):
    __tablename__ = 'agent_schema_versions'
    version = Column(Integer, primary_key=True, autoincrement=False)


def verify(conn, table):
    schema = inspect(conn)
    actual = {c['name']: c for c in schema.get_columns(table.name)}
    for column in table.columns:
        field = actual.get(column.name)
        expected = column.type.compile(dialect=conn.dialect).upper()
        found = str(field['type']).upper().split(' COLLATE')[0] if field else None
        expected = expected.split(' COLLATE')[0]
        if expected == 'BOOL':
            expected = 'TINYINT'
        if not field or found != expected or field['nullable'] != column.nullable:
            raise RuntimeError(f'Incompatible schema: {table.name}.{column.name} ({found}, expected {expected})')
    if schema.get_pk_constraint(table.name)['constrained_columns'] != list(table.primary_key.columns.keys()):
        raise RuntimeError(f'Unexpected primary key: {table.name}')
    for fk in table.foreign_keys:
        if not any(key['constrained_columns'] == [fk.parent.name] and
                   key['referred_table'] == fk.column.table.name and
                   key['referred_columns'] == [fk.column.name] and
                   key['options'].get('ondelete') == fk.ondelete
                   for key in schema.get_foreign_keys(table.name)):
            raise RuntimeError(f'Unexpected foreign key: {fk.parent}')
    if table is Run.__table__ and not any(
            key['column_names'] == ['session_id','client_request_id']
            for key in schema.get_unique_constraints(table.name)):
        raise RuntimeError('Missing run idempotency key')


def migrate(bind):
    with bind.begin() as conn:
        for model in (User, ChatSession, ChatMessage, Version, Run, RunGraph, Evidence, Event, Document,
                      KnowledgeBase, KnowledgeDocument, Chunk, RunKnowledge):
            table = model.__table__
            table.create(conn, checkfirst=True)
            if model is User and conn.dialect.name == 'mysql':
                password = next(c for c in inspect(conn).get_columns('user') if c['name'] == 'password')
                if password['type'].length < 128:
                    conn.exec_driver_sql("ALTER TABLE `user` MODIFY COLUMN `password` VARCHAR(128) NOT NULL COMMENT '密码'")
            if model is User and any(
                    column['name'] == 'id_number' and not column['nullable']
                    for column in inspect(conn).get_columns(table.name)):
                conn.exec_driver_sql("ALTER TABLE `user` MODIFY COLUMN `id_number` VARCHAR(18) NULL COMMENT '身份证号'")
            verify(conn, table)
        versions = set(conn.scalars(select(Version.version)))
        known = range(6)  # v5: p0_3_bcrypt_and_run_graphs
        if versions.difference(known):
            raise RuntimeError('Unknown schema version')
        for version in known:
            if version not in versions:
                conn.execute(Version.__table__.insert().values(version=version))
        if not conn.scalar(select(KnowledgeBase.id).where(KnowledgeBase.id == 'public')):
            conn.execute(KnowledgeBase.__table__.insert().values(
                id='public', name='国博公共资料库', visibility='public', active_revision=0))


if __name__ == '__main__':
    migrate(engine)
