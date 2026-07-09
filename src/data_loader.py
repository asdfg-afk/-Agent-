from __future__ import annotations

import json
from pathlib import Path

from .schemas import DEFAULT_WEIGHTS


def read_json(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"Missing input file: {path}")
    with path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON list in {path}")
    return data


def load_eval_criteria(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Missing criteria file: {path}")
    raw_text = path.read_text(encoding="utf-8")
    return {
        "raw_text": raw_text,
        "dimensions": [
            "accuracy",
            "helpfulness",
            "tone",
            "hallucination_risk",
            "reference_alignment",
        ],
        "weights": DEFAULT_WEIGHTS,
    }


def load_eval_cases(auto_replies_path: Path, human_ref_path: Path) -> list[dict]:
    auto_replies = read_json(auto_replies_path)
    human_refs = read_json(human_ref_path)
    refs_by_id = {item["id"]: item for item in human_refs if "id" in item}

    cases: list[dict] = []
    for item in auto_replies:
        case_id = item.get("id")
        if not case_id:
            raise ValueError("Found auto reply item without id.")
        ref = refs_by_id.get(case_id, {})
        cases.append(
            {
                "id": case_id,
                "user_question": item.get("user_question", ""),
                "auto_reply": item.get("auto_reply", ""),
                "human_reference": ref.get("human_reference", ""),
                "annotator_notes": ref.get("annotator_notes", ""),
            }
        )
    return cases
