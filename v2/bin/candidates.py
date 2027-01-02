#!/usr/bin/env python3
"""The candidate file every search engine writes: peasoup's XML layout.

Keeping peasoup's layout means that folding, the database watchdog and older One Ring tools can read
the candidates of any engine. Only the standard library is used, so this runs in every container.

    period  s, at the segment's reference epoch      acc   m/s^2      jerk  m/s^3
    snr     the engine's own detection statistic     nh    log2(harmonics summed), as in peasoup
"""
import sys
import uuid
import xml.etree.ElementTree as ET

FIELDS = {'period': float, 'opt_period': float, 'dm': float, 'acc': float, 'jerk': float, 'pb': float, 'a1': float,
          'phi': float, 't0': float, 'omega': float, 'ecc': float, 'nh': int, 'snr': float, 'folded_snr': float,
          'is_adjacent': int, 'is_physical': int, 'ddm_count_ratio': float, 'ddm_snr_ratio': float, 'nassoc': int}
UUID = 'search_candidates_database_uuid'


def write(path, header, search, segment, dms, candidates):
    """Write candidates, given as dictionaries, strongest first. Missing fields are written as 0.

    header   the filterbank header
    search   'infilename', 'cdm', 'size' (transform length) and the engine's own settings
    segment  'segment_start_sample', 'segment_nsamples', 'segment_pepoch'
    """
    root = ET.Element('peasoup_search')

    def section(name, values):
        element = ET.SubElement(root, name)
        for key, value in values.items():
            ET.SubElement(element, key).text = '' if value is None else str(value)
        return element

    # Older tools find these sections by position, so the order matters.
    section('misc_info', {})
    section('header_parameters', header)
    section('search_parameters', search)
    section('segment_parameters', segment)
    trials = ET.SubElement(root, 'dedispersion_trials', count=str(len(dms)))
    for i, dm in enumerate(dms):
        ET.SubElement(trials, 'trial', id=str(i)).text = str(dm)
    ET.SubElement(root, 'acceleration_trials', count='0')
    section('cuda_device_parameters', {})

    parent = ET.SubElement(root, 'candidates')
    for i, candidate in enumerate(sorted(candidates, key=lambda c: -c['snr'])):
        element = ET.SubElement(parent, 'candidate', id=str(i))
        for field, kind in FIELDS.items():
            ET.SubElement(element, field).text = repr(kind(candidate.get(field, 0)))
        ET.SubElement(element, UUID).text = str(uuid.uuid4())
    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)


def read(path):
    """Return (header, search, segment, candidates); the first three hold strings."""
    root = ET.parse(path).getroot()
    header, search, segment = ({e.tag: (e.text or '').strip() for e in root.find(name)}
                               for name in ('header_parameters', 'search_parameters', 'segment_parameters'))
    candidates = []
    for element in root.find('candidates'):
        text = {e.tag: e.text for e in element}
        candidate = {field: kind(float(text.get(field) or 0)) for field, kind in FIELDS.items()}
        candidate['cand_id_in_file'] = int(element.get('id'))
        candidate[UUID] = text.get(UUID)
        candidates.append(candidate)
    return header, search, segment, candidates


def tag(source, destination):
    """Copy peasoup's own output, giving each candidate the id it will have in the database."""
    tree = ET.parse(source)
    candidates = tree.getroot().findall('candidates/candidate')
    for candidate in candidates:
        ET.SubElement(candidate, UUID).text = str(uuid.uuid4())
    tree.write(destination, encoding='utf-8', xml_declaration=True)
    return len(candidates)


if __name__ == '__main__':
    if len(sys.argv) != 4 or sys.argv[1] != 'tag':
        sys.exit('Usage: candidates.py tag <peasoup overview.xml> <candidates.xml>')
    print(tag(sys.argv[2], sys.argv[3]))
