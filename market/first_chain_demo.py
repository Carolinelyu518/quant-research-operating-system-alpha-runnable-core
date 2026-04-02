#!/usr/bin/env python3
"""Run the first-chain demo across the four core runtime objects."""

from __future__ import annotations

import json
from pathlib import Path

from market.alpha_ir_runtime import create_alpha_ir, load_alpha_ir
from market.experiment_batch_runtime import create_experiment_batch
from market.qualification_packet_runtime import create_qualification_packet
from market.rulebook_runtime import activate_rulebook, attach_rulebook_ref, load_active_rulebook


ROOT = Path(__file__).resolve().parents[1]
CONTRACTS_DIR = ROOT / "market" / "contracts"
DEMO_DIR = ROOT / "market" / "runtime" / "demo"


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def run_demo() -> Path:
    DEMO_DIR.mkdir(parents=True, exist_ok=True)

    rulebook_path = CONTRACTS_DIR / "rulebook_v1.example.json"
    alpha_ir_path = CONTRACTS_DIR / "alpha_ir_v1.example.json"
    experiment_batch_path = CONTRACTS_DIR / "experiment_batch_v1.example.json"
    qualification_packet_path = CONTRACTS_DIR / "qualification_packet_v1.example.json"

    previous_demo_exists = (DEMO_DIR / "first_chain_demo_summary.json").exists()

    active_rulebook_path = activate_rulebook(rulebook_path)
    active_rulebook = load_active_rulebook()

    alpha_obj = _read_json(alpha_ir_path)
    alpha_obj = attach_rulebook_ref(alpha_obj, active_rulebook)
    alpha_runtime_path = create_alpha_ir(alpha_obj)

    alpha_loaded = load_alpha_ir(alpha_obj["alpha_id"])
    rulebook_ref = alpha_loaded.get("rulebook_ref", {})

    experiment_batch = _read_json(experiment_batch_path)
    experiment_batch["rulebook_ref"] = rulebook_ref
    experiment_batch["alpha_ref"] = {
        "alpha_id": alpha_loaded["alpha_id"],
        "status": alpha_loaded["status"],
        "version": alpha_loaded["version"],
    }
    experiment_batch_runtime_path = create_experiment_batch(experiment_batch)

    qualification_packet = _read_json(qualification_packet_path)
    qualification_packet["linked_rulebook_id"] = rulebook_ref.get("rulebook_id")
    qualification_packet["alpha_ref"] = {
        "alpha_id": alpha_loaded["alpha_id"],
        "status": alpha_loaded["status"],
        "version": alpha_loaded["version"],
    }
    qualification_packet_runtime_path = create_qualification_packet(qualification_packet)

    summary = {
        "seed_status": "rewrote_existing_demo_chain" if previous_demo_exists else "created_demo_chain",
        "rulebook_runtime_path": str(active_rulebook_path),
        "alpha_ir_runtime_path": str(alpha_runtime_path),
        "experiment_batch_runtime_path": str(experiment_batch_runtime_path),
        "qualification_packet_runtime_path": str(qualification_packet_runtime_path),
        "active_rulebook_ref": rulebook_ref,
        "alpha_id": alpha_loaded["alpha_id"],
        "experiment_batch_id": experiment_batch["experiment_batch_id"],
        "qualification_packet_id": qualification_packet["qualification_packet_id"],
    }

    summary_path = DEMO_DIR / "first_chain_demo_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary_path


if __name__ == "__main__":
    print(run_demo())
