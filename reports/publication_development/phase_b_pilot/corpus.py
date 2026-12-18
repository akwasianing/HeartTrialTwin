"""Source-bound evidence view shared by every Phase B adapter."""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
GRAPH = "artifacts/cohort_scaling/HTT-KG-AACT-20260905-FULL2824-v1"
ARCHIVE = "full_system_feasibility/v2_longitudinal_pilot_v1"
HISTORY = "reports/longitudinal_pilot_poster_20261105_v1/output"
PROTOCOL = "gnn_graphrag/protocols/HTT-GNN-ASSOC-PROTOCOL-v2"
FEATURES = "gnn_graphrag/feature_artifacts/HTT-GNN-ASSOC-FEATURES-v1"
SNAPSHOT = "2026-09-05"
GRAPH_SHA = "3ef82624d131b36abc1eb9ad4e89b3439fed9f9600b92262c21bbcbfe6cf8757"
STATUS = "PROVISIONAL_NOT_INDEPENDENTLY_ADJUDICATED"

# An intervention/type or an outcome measure/type/time frame is one source atom.
TABLES = {
    "conditions": ("submitted_condition", "ConditionTerm", "trial_submitted_condition", "HAS_SUBMITTED_CONDITION", ("name",)),
    "browse_conditions": ("browse_condition", "ConditionTerm", "trial_browse_condition", "HAS_BROWSE_CONDITION", ("mesh_term",)),
    "interventions": ("intervention", "Intervention", "trial_intervention", "HAS_INTERVENTION", ("name", "intervention_type")),
    "sponsors": ("lead_sponsor", "Sponsor", "trial_sponsor", "LEAD_SPONSORED_BY", ("name", "agency_class")),
    "design_outcomes": ("planned_outcome", "PlannedOutcome", "trial_planned_outcome", "HAS_PLANNED_OUTCOME", ("measure", "outcome_type", "time_frame")),
}
FIELD_LABEL = {
    "brief_title": "Registered brief title", "study_type": "Registered study type",
    "phase": "Registered phase", "submitted_condition": "Submitted condition",
    "browse_condition": "Browse condition", "intervention": "Registered intervention",
    "lead_sponsor": "Lead sponsor", "planned_outcome": "Registered planned outcome",
    "recorded_status": "Archived recorded registry status",
}


def sha(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_source_pins(root=ROOT):
    receipt = read_json(HERE / "PRE_IMPLEMENTATION_RECEIPT.json")
    for path, expected in receipt["observed_source_sha256"].items():
        require(sha(root / path) == expected, f"Source hash mismatch: {path}")
    return receipt


@dataclass(frozen=True)
class Atom:
    key: str
    nct: str
    field: str
    date: str
    path: str
    source_id: str
    values: tuple[str, ...]
    relationship: str = ""
    node: str = ""
    archive_id: str = ""

    def text(self):
        return f"{FIELD_LABEL[self.field]} | " + " | ".join(self.values)

    def record(self):
        return asdict(self)


def read_cache(graph, table):
    with (graph / f"source_cache/{table}.jsonl").open(encoding="utf-8") as handle:
        yield from map(json.loads, handle)


def load_corpus(root=ROOT):
    """Verify pinned inputs, then use original cached source rows and graph bindings."""
    g = root / GRAPH
    require(sha(g / "full_cohort_manifest.json") == GRAPH_SHA, "Unexpected graph manifest")
    manifest = read_json(g / "full_cohort_manifest.json")
    for name, digest in manifest["files_sha256"].items():
        require(sha(g / name) == digest, f"Graph checksum mismatch: {name}")
    require(manifest["snapshot_date"] == SNAPSHOT, "wrong snapshot")
    ids = {r["nct_id"] for r in read_csv(g / "cohort_membership.csv")}
    require(len(ids) == 2824, "wrong cohort size")
    atoms = []
    for r in read_cache(g, "studies"):
        nct = r["nct_id"]
        require(nct in ids, "studies row outside the cohort")
        for field in ("brief_title", "study_type", "phase"):
            if r[field]:
                atoms.append(Atom(f"{SNAPSHOT}:studies:{nct}:{field}", nct, field, SNAPSHOT,
                                  f"{GRAPH}/source_cache/studies.jsonl", nct, (r[field],)))
    for table, (field, label, edge, relationship, properties) in TABLES.items():
        bindings = {}
        for r in read_csv(g / f"relationships_{edge}.csv"):
            require(r[":TYPE"] == relationship and r["source_table"] == table + ".txt",
                    "wrong graph relationship")
            for source_id in (r.get("source_record_ids") or r["source_record_id"]).split(";"):
                key = (r[":START_ID(Trial)"], source_id)
                require(key not in bindings, f"Duplicate source binding: {key}")
                bindings[key] = r[f":END_ID({label})"]
        for r in read_cache(g, table):
            if table == "sponsors" and r["lead_or_collaborator"].casefold() != "lead":
                continue
            nct, source_id = r["nct_id"], r["id"]
            node = bindings.pop((nct, source_id))
            require(nct in ids, "edge owner outside the cohort")
            atoms.append(Atom(f"{SNAPSHOT}:{table}:{nct}:{source_id}", nct, field, SNAPSHOT,
                              f"{GRAPH}/source_cache/{table}.jsonl", source_id,
                              tuple(r[k] for k in properties), relationship, node))
        require(not bindings, f"Graph binding missing source row: {table}")

    archive_path = f"{ARCHIVE}/pilot_observations.csv"
    original = read_csv(root / archive_path)
    raw = {(r["nct_id"], r["snapshot_id"]): r for r in original}
    verified = read_csv(root / HISTORY / "observations_verified.csv")
    receipt = read_json(HERE / "PRE_IMPLEMENTATION_RECEIPT.json")["observed_source_sha256"]
    for path in (archive_path, f"{HISTORY}/observations_verified.csv"):
        require(sha(root / path) == receipt[path], f"Archive projection checksum mismatch: {path}")
    require(len(raw) == len(original) == len(verified) == 72, "Archived panel identity mismatch")
    for r in verified:
        nct, archive = r["nct_id"], r["snapshot_id"]
        date, status = r["snapshot_observation_date"], r["recorded_status"]
        source = raw.pop((nct, archive))
        require(nct in ids and date == source["snapshot_created_at"][:10]
                and status == source["overall_status"], "Archive status/date identity mismatch")
        atoms.append(Atom(f"{date}:archive:{archive}:{nct}:overall_status", nct, "recorded_status",
                          date, archive_path, r["source_csv_row"], (status,), archive_id=archive))
    require(not raw, "Missing archive binding")
    ordered = {a.key: a for a in sorted(atoms, key=lambda a: a.key)}
    require(len(ordered) == len(atoms), "duplicate canonical evidence key")
    return ordered, ids
