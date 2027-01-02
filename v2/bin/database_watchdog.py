#!/usr/bin/env python3
"""Send the progress and results of a v2 run to the database, through Kafka.

This is the v1 watchdog with a small translation in front: v2 tasks carry their ids in one 'meta' map
and any search engine writes candidates.xml, while v1 expects separate inputs and peasoup's name.

    database_watchdog.py watchdog.yaml        (the same settings file as v1)
"""
import json
import os
import sys
import time
import traceback
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', '..', 'scripts'))
import kafka_watchdog as v1       # noqa: E402
from uuid_utils import UUIDUtility      # noqa: E402

# v2 process -> (column of the processing table with the id of its settings, where that id is in the task's meta map)
PROGRAMS = {
    'inject': ('program_id', lambda meta: meta['inject']['program_id']),
    'clean': ('filtool_id', lambda meta: meta['clean']['program_id']),
    'peasoup': ('peasoup_id', lambda meta: meta['program_id']),
    'presto': ('program_id', lambda meta: meta['program_id']),
    'prestozl': ('program_id', lambda meta: meta['program_id']),
    'riptide': ('program_id', lambda meta: meta['program_id']),
    'pick': (None, None),
    'fold': ('pulsarx_id', lambda meta: meta['fold']['program_id']),
    'heuristics': (None, None),
    'pics': (None, None),
}
# v1 decides what to do with a result from the task name. All searches are treated alike.
V1_NAMES = {'inject': 'filtool', 'clean': 'filtool', 'peasoup': 'peasoup', 'presto': 'peasoup', 'prestozl': 'peasoup',
            'riptide': 'peasoup', 'pick': 'candy_picker', 'fold': 'pulsarx', 'heuristics': 'post_folding_heuristics', 'pics': 'pics'}
# What to call them in the database, where that is not the v1 name.
PROGRAM_NAMES = {'inject': 'inception', 'presto': 'presto', 'prestozl': 'prestozl', 'riptide': 'riptide'}


class Lineage:
    """Remembers which data product each file is, so that a task's inputs can be linked."""

    def __init__(self):
        self.ids = {}

    def remember(self, workdir, names, ids):
        self.ids.update({os.path.join(workdir, name): dp for name, dp in zip(names.split(), ids.split())})

    def find(self, value):
        paths = value if isinstance(value, list) else [value]
        return [self.ids[p] for p in (str(path).removeprefix('file://') for path in paths) if p in self.ids]


def translate(event, lineage):
    """Return a v2 event in the form the v1 watchdog reads, or None if it is not recorded."""
    process = event['task']['process'].split(':')[-1]
    inputs = {item['name']: item['value'] for item in event['task']['inputs']}
    meta = inputs.pop('job', None) or inputs.pop('beam', None)
    if process not in PROGRAMS or not isinstance(meta, dict):
        return None

    column, find_id = PROGRAMS[process]
    given = {'program_name': PROGRAM_NAMES.get(process, V1_NAMES[process]), 'pipeline_id': meta['pipeline_id'],
             'hardware_id': meta['hardware_id'], 'beam_id': meta['beam_id'], 'input_dp': ''}
    if column:
        given[column] = find_id(meta)
    if process == 'inject' or (process == 'clean' and not meta['inject']):
        linked = meta['dp_ids']
    else:
        linked = [dp for value in inputs.values() for dp in lineage.find(value)]
    given['input_dp_id'] = ' '.join(dict.fromkeys(linked))

    results = {item['name']: item['value'] for item in event['task']['outputs'] if item['value'] is not None}
    if process in ('inject', 'clean'):
        results['coherent_dm'] = meta['coherent_dm']
    if process == 'fold':
        given['foldGroupName'] = meta['search']['name']
    if event['status'] == 'COMPLETED' and results.get('output_dp'):
        lineage.remember(event['workdir'], results['output_dp'], results['output_dp_id'])
        # Later tasks can also read a result from where it was published, such as a filterbank with keep_filterbank.
        directories = (results.get('publish_dir') or '').split()
        if len(directories) == 1:
            lineage.remember(directories[0], results['output_dp'], results['output_dp_id'])

    def listed(values):
        return [{'name': name, 'value': value} for name, value in values.items()]
    return {**event, 'task_name': V1_NAMES[process],
            'task': {**event['task'], 'inputs': listed(given), 'outputs': listed(results)}}


class Parser(v1.ProcessDataParser):
    lineage = Lineage()

    def __init__(self, data):
        super().__init__(data)
        for fields in self.fields_by_status.values():
            fields['inputs'].append('program_id')

    def parse(self):
        translated = (translate(event, self.lineage) for event in self.data)
        self.data = [event for event in translated if event]
        return super().parse()


def recall(directory):
    """Read the finished tasks of earlier event files, so a restarted watchdog can still link inputs."""
    for name in sorted(os.listdir(directory)):
        if name.endswith('.json'):
            with open(os.path.join(directory, name)) as f:
                for event in json.load(f):
                    translate(event, Parser.lineage)


class Results(v1.DataProductOutputHandler):
    """Adds the jerk, which v1 leaves out, and accepts searches without candidates and any PICS model."""

    @staticmethod
    def get_xml_cands(xml_file):
        if ET.parse(xml_file).getroot().find('candidates/candidate') is None:
            return pd.DataFrame()
        return v1_results.get_xml_cands(xml_file)

    def send_data_product_outputs(self, **task):
        super().send_data_product_outputs(**task)
        if task['taskname'] == 'candy_picker':
            # Mark the candidates that were left out as repeats, as v1 does.
            filters = self.candidate_filter_lookup_table
            filter_id = int(filters.loc[filters['name'] == 'candy_picker', 'id'].values[0])
            for name, dp_id in zip(task['filename_list'].split(), task['output_dp_id_list'].split()):
                if name.endswith('_rejected.xml'):
                    self.xml_to_kafka_producer(os.path.join(task['workdir'], name), task['beam_id'], task['hardware_id'],
                                               UUIDUtility.convert_uuid_string_to_binary(dp_id), candidate_filter_id=filter_id,
                                               created_by_run_name=task['run_name'])

    def pics_to_kafka_producer(self, results_csv_file):
        # v1 looks for the model files next to the directory it was started from, and quits if there are none.
        table = pd.read_csv(results_csv_file)
        prefix = 'cand_tracker_database_uuid_'
        for column in table.columns[table.columns.str.startswith(prefix)]:
            model = column[len(prefix):]
            filters = self.candidate_filter_lookup_table
            filter_id = int(filters.loc[filters['name'] == model, 'id'].values[0])
            for _, row in table.iterrows():
                self.kafka_producer_candidate_tracker.produce_message(self.candidate_tracker_topic, {
                    'id': UUIDUtility.convert_uuid_string_to_binary(row[column]),
                    'search_candidate_id': UUIDUtility.convert_uuid_string_to_binary(row['search_candidates_database_uuid']),
                    'fold_candidate_id': UUIDUtility.convert_uuid_string_to_binary(row['fold_candidates_database_uuid']),
                    'candidate_filter_id': filter_id, 'value': float(row[model]) if np.isfinite(row[model]) else None})

    def xml_to_kafka_producer(self, xml_file, *args, **kwargs):
        jerks = {row['search_candidates_database_uuid']: row['jerk'] for _, row in self.get_xml_cands(xml_file).iterrows()}
        producer = self.kafka_producer_search_candidate

        class WithJerk:
            @staticmethod
            def produce_message(topic, message):
                jerk = jerks[UUIDUtility.convert_binary_uuid_to_string(message['id'])]
                producer.produce_message(topic, {**message, 'jerk': f'{jerk:.15f}'})

        self.kafka_producer_search_candidate = WithJerk
        try:
            super().xml_to_kafka_producer(xml_file, *args, **kwargs)
        finally:
            self.kafka_producer_search_candidate = producer


class Processor(v1.JsonFileProcessor):
    """Records each task by itself, so that a problem with one does not lose the others or stop the watchdog."""
    read = set()

    def process_json(self, path):
        self.read.add(os.path.basename(path))
        super().process_json(path)

    def process_data(self, data):
        for item in data:
            try:
                if item['status'] == 'COMPLETED' and not item.get('output_dp'):
                    # A fold that selected nothing has finished, but has no products to record.
                    finished = v1.KafkaProducer.convert_row_types(v1.ProcessingHandler.filter_and_rename(item))
                    self.kafka_producer_processing.produce_message(self.processing_topic, finished)
                else:
                    super().process_data([item])
            except (Exception, SystemExit):
                v1.logging.error(f"Could not record {item['task_name']} in {item.get('workdir')}:\n{traceback.format_exc()}")


class Observer(v1.PollingObserver):
    """Also reads files that were written after v1 listed the directory and before it began to watch it."""
    listed = set()

    def schedule(self, handler, directory, **options):
        self.handler, self.directory = handler, directory
        return super().schedule(handler, directory, **options)

    def start(self):
        super().start()
        time.sleep(1)       # the watching thread needs a moment
        for name in sorted(set(os.listdir(self.directory)) - self.listed - self.handler.read):
            if name.endswith('.json'):
                v1.logging.info(f'Reading {name}, written during the start')
                self.handler.process_json(os.path.join(self.directory, name))


v1_results = v1.DataProductOutputHandler
v1.PollingObserver = Observer
v1.ProcessDataParser = Parser
v1.ProcessingHandler.column_order.append('program_id')
v1.DataProductOutputHandler = Results
v1.JsonFileProcessor = Processor

if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    settings = v1.load_config(sys.argv[1])
    Observer.listed = set(os.listdir(settings['directory']))
    recall(settings['directory'])
    v1.main(settings)
