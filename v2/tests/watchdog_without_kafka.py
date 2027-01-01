#!/usr/bin/env python3
"""Run the watchdog over the event files of a finished run, writing straight to a test database.

Each message is checked against the same Avro schema Kafka would use, then inserted as Kafka Connect does.

    watchdog_without_kafka.py results/database_events db.env
"""
import glob
import os
import sys

import fastavro
import sqlalchemy

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bin'))
import database_watchdog as v2        # noqa: E402

SCHEMAS = os.path.join(HERE, '..', '..', 'include', 'avro_schema')
TABLES = {'processing': 'Processing', 'processing_dp_inputs': 'ProcessingDpInputs', 'data_product': 'DataProduct',
          'search_candidate': 'SearchCandidate', 'fold_candidate': 'FoldCandidate', 'candidate_tracker': 'CandidateTracker'}

events, env_file = sys.argv[1:]
login = dict(line.strip().split('=', 1) for line in open(env_file) if '=' in line)
engine = sqlalchemy.create_engine(sqlalchemy.engine.URL.create(
    'mysql+pymysql', login['DB_USERNAME'], login['DB_PASSWORD'], login['DB_HOST'], int(login['DB_PORT']), login['DB_NAME']))
metadata = sqlalchemy.MetaData()
metadata.reflect(engine)


class Producer:
    counts = {}

    def __init__(self, table):
        path = os.path.join(SCHEMAS, f'{TABLES[table]}.avsc')
        v2_path = os.path.join(HERE, '..', 'database', f'{TABLES[table]}.avsc')
        self.schema = fastavro.schema.load_schema(v2_path if os.path.exists(v2_path) else path)

    def produce_message(self, topic, message):
        fields = {field['name'] for field in self.schema['fields']}
        message = {k: v for k, v in message.items() if k in fields}      # as the Avro serializer does
        fastavro.validate(message, self.schema)
        with engine.begin() as connection:
            connection.execute(metadata.tables[topic].insert().prefix_with('IGNORE')
                               if topic == 'processing_dp_inputs' else
                               sqlalchemy.dialects.mysql.insert(metadata.tables[topic])
                               .on_duplicate_key_update(**message), message)
        self.counts[topic] = self.counts.get(topic, 0) + 1


lookup = {name: v2.v1.load_lookup_table(os.path.join(events, f'{name}.csv')) for name in ('file_type', 'candidate_filter')}
producers = [Producer(table) for table in TABLES]
processor = v2.v1.JsonFileProcessor(events, *producers, *TABLES, lookup['file_type'], lookup['candidate_filter'])
failures = []
v2.v1.logging.error = lambda text: failures.append(text)
for path in sorted(glob.glob(os.path.join(events, '*.json'))):
    processor.process_json(path)
print(Producer.counts)
if failures:
    sys.exit('\n'.join(map(str, failures[:6])))
