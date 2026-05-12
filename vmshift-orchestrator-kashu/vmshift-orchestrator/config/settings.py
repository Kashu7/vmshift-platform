"""
VMShift — Settings & Deployment Config
© 2026 Kashu. All Rights Reserved.
"""

import os
import yaml
from pydantic import BaseModel, Field
from typing import Optional


class Settings(BaseModel):
    # LLM
    llm_provider: str = "anthropic"
    llm_model: str    = "claude-sonnet-4-20250514"
    llm_temperature: float = 0.1

    # VMware
    vcenter_host: str  = ""
    vcenter_user: str  = ""
    vcenter_pass: str  = ""
    vrni_host: str     = ""
    vrni_token: str    = ""

    # OpenShift
    ocp_api_url: str          = ""
    ocp_token: str            = ""
    ocp_migration_namespace: str = "migration-waves"
    ocp_registry: str         = "image-registry.openshift-image-registry.svc:5000"

    # Neo4j
    neo4j_url: str   = "bolt://localhost:7687"
    neo4j_user: str  = "neo4j"
    neo4j_pass: str  = ""

    # Kafka
    kafka_bootstrap: str = "localhost:9092"

    # Agent settings
    mcs_high_threshold: int   = 75
    capacity_headroom_pct: int = 120
    validation_window_min: int = 30
    stabilization_days: int   = 7
    max_parallel_builds: int  = 4
    skip_blocked: bool        = False
    auto_rollback: bool       = True

    # Notifications
    slack_webhook: str    = ""
    pagerduty_key: str    = ""

    # Paths
    output_dir: str    = "/tmp/vmshift"
    audit_log: str     = "/tmp/vmshift/audit.jsonl"

    @classmethod
    def from_yaml(cls, path: str) -> "Settings":
        if not os.path.exists(path):
            return cls()
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        # Flatten nested YAML into flat kwargs
        flat = {}
        for section, values in data.items():
            if isinstance(values, dict):
                for k, v in values.items():
                    flat[f"{section}_{k}"] = v
            else:
                flat[section] = values
        # Override with environment variables (env takes precedence over YAML)
        for field in cls.model_fields:
            env_key = f"VMSHIFT_{field.upper()}"
            if env_val := os.environ.get(env_key):
                flat[field] = env_val
        return cls(**{k: v for k, v in flat.items() if k in cls.model_fields})
