"""Read committed optical regression samples from explicit manifest memberships."""
import json
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_bytes())


def record_dir(record_id):
    return ROOT / "records" / record_id[5:7] / record_id


def sample_ids(*manifest_numbers):
    ids = []
    for number in manifest_numbers:
        path = ROOT / "maintenance" / "manifests" / f"intake-{number:04d}.json"
        accepted = read_json(path)["accepted_record_ids"]
        if not accepted or len(accepted) != len(set(accepted)):
            raise AssertionError(f"empty or duplicate regression samples in {path}")
        ids.extend(accepted)
    return sorted(ids)


def samples(*manifest_numbers):
    for record_id in sample_ids(*manifest_numbers):
        folder = record_dir(record_id)
        yield folder, read_json(folder / "record.json")


@cache
def corpus_records():
    from os_optics_lens.corpus import load_corpus

    return {record.record_id: record for record in load_corpus(ROOT).records}
