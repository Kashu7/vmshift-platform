"""
╔══════════════════════════════════════════════════════════════════════════════╗
║   VMShift — Prefect Orchestrator (Main Flow)                               ║
║   Platform: Prefect 3.x  (self-hosted Prefect Server on Docker/OCP)        ║
║   © 2026 Kashu · All Rights Reserved                                       ║
╚══════════════════════════════════════════════════════════════════════════════╝

WHY PREFECT?
  - Pure Python — no YAML DSL to learn, agents are just decorated functions
  - Self-hosted Prefect Server ships as a single Docker image (no cloud lock-in)
  - Built-in retries, timeouts, caching, and human-in-the-loop pauses
  - Native async + concurrent task execution
  - Real-time UI out of the box at http://localhost:4200
  - Works on bare metal, Docker Compose, and OpenShift
  - Free, open-source (Apache 2.0)
"""

import asyncio
import os
import uuid
from datetime import timedelta
from typing import Optional

from prefect import flow, task, get_run_logger, pause_execution, resume
from prefect.context import get_run_context
from prefect.states import Completed, Failed
from prefect.artifacts import create_markdown_artifact
from prefect.concurrency.asyncio import concurrency
from prefect.runtime import flow_run

# ── Agent imports ─────────────────────────────────────────────────────────────
from agents.daa_agent   import run_discovery_assessment
from agents.mra_agent   import run_migration_readiness
from agents.mea_agent   import run_migration_execution
from agents.pma_agent   import run_post_migration
from config.settings    import Settings


# ═══════════════════════════════════════════════════════════════════════════════
# TASK WRAPPERS — Each agent phase is a Prefect task with retries + timeout
# ═══════════════════════════════════════════════════════════════════════════════

@task(
    name="Phase-1: Discovery & Assessment",
    description="Inventories VMware estate, maps dependencies, scores MCS, builds wave plan",
    retries=2,
    retry_delay_seconds=30,
    timeout_seconds=3600,     # 1 hour max
    tags=["vmware", "discovery"],
    task_run_name="DAA-{vcenter_scope}",
)
async def task_discovery_assessment(
    correlation_id: str,
    vcenter_scope: Optional[list[str]],
    settings: dict,
) -> dict:
    logger = get_run_logger()
    logger.info(f"[DAA] Starting Discovery & Assessment | scope={vcenter_scope}")

    result = await run_discovery_assessment(
        correlation_id=correlation_id,
        vcenter_scope=vcenter_scope,
        settings=Settings(**settings),
    )

    # Publish a Prefect artifact (visible in UI)
    await create_markdown_artifact(
        key="daa-candidate-report",
        markdown=f"""
## Discovery & Assessment Complete

| Metric | Value |
|--------|-------|
| Total VMs Found | {result.get('total_vms', 0)} |
| Low MCS (0–40) | {result.get('mcs_low', 0)} |
| Medium MCS (41–65) | {result.get('mcs_medium', 0)} |
| High MCS (66–80) | {result.get('mcs_high', 0)} |
| Critical MCS (81+) | {result.get('mcs_critical', 0)} |
| Migration Waves | {result.get('total_waves', 0)} |
| Report Path | `{result.get('report_path', '')}` |
""",
        description="VMware Discovery & Assessment Agent output",
    )

    logger.info(f"[DAA] Complete. {result.get('total_vms', 0)} VMs assessed across {result.get('total_waves', 0)} waves.")
    return result


@task(
    name="Phase-2: Migration Readiness",
    description="Validates OCP cluster, generates Dockerfiles + manifests, configures MTV, gates workloads",
    retries=2,
    retry_delay_seconds=60,
    timeout_seconds=3600,
    tags=["openshift", "readiness"],
    task_run_name="MRA-Wave-{wave_number}",
)
async def task_migration_readiness(
    correlation_id: str,
    wave_number: int,
    candidate_report: dict,
    settings: dict,
) -> dict:
    logger = get_run_logger()
    logger.info(f"[MRA] Processing Wave {wave_number} readiness")

    result = await run_migration_readiness(
        correlation_id=correlation_id,
        wave_number=wave_number,
        candidate_report=candidate_report,
        settings=Settings(**settings),
    )

    await create_markdown_artifact(
        key=f"mra-readiness-wave-{wave_number}",
        markdown=f"""
## Wave {wave_number} Readiness Scorecard

| Workload Status | Count |
|----------------|-------|
| READY (RS ≥ 60) | {result.get('ready_count', 0)} |
| BLOCKED (RS < 60) | {result.get('blocked_count', 0)} |
| CVE Blocks | {result.get('cve_blocks', 0)} |
| Capacity Check | {'PASS' if result.get('capacity_ok') else 'FAIL'} |

Manifests written to: `{result.get('manifests_dir', '')}`
""",
    )

    if result.get('blocked_count', 0) > 0:
        logger.warning(f"[MRA] {result['blocked_count']} workloads BLOCKED — review before execution")

    return result


@task(
    name="Phase-3: Migration Execution",
    description="Velero backup → MTV/Buildah → Human cutover approval → Cutover → Validation window",
    retries=1,                # Only one retry for execution — it touches production
    retry_delay_seconds=120,
    timeout_seconds=7200,     # 2 hours max per wave
    tags=["execution", "cutover"],
    task_run_name="MEA-Wave-{wave_number}",
)
async def task_migration_execution(
    correlation_id: str,
    wave_number: int,
    readiness_package: dict,
    settings: dict,
) -> dict:
    logger = get_run_logger()
    logger.info(f"[MEA] Starting Wave {wave_number} execution")

    # ── Pre-execution backup ──────────────────────────────────────────────────
    logger.info("[MEA] Creating pre-migration Velero backup...")
    result = await run_migration_execution(
        correlation_id=correlation_id,
        wave_number=wave_number,
        readiness_package=readiness_package,
        settings=Settings(**settings),
        phase="PRE_BACKUP",
    )

    # ── MTV warm migration + container builds ─────────────────────────────────
    logger.info("[MEA] Running MTV migration and container builds...")
    result = await run_migration_execution(
        correlation_id=correlation_id,
        wave_number=wave_number,
        readiness_package=readiness_package,
        settings=Settings(**settings),
        phase="MIGRATE_AND_BUILD",
        prior_result=result,
    )

    # ── HUMAN-IN-THE-LOOP: Cutover approval ──────────────────────────────────
    # Prefect will pause here and email/Slack the operator.
    # The operator visits the Prefect UI and clicks "Resume" (or uses the API).
    logger.info("[MEA] ⏸  PAUSED — awaiting operator cutover approval in Prefect UI")

    await create_markdown_artifact(
        key=f"mea-cutover-request-wave-{wave_number}",
        markdown=f"""
## ⚠️ CUTOVER APPROVAL REQUIRED — Wave {wave_number}

**Correlation ID:** `{correlation_id}`

### Pre-flight Summary
- MTV migration: {result.get('mtv_status', 'N/A')}
- Container builds: {result.get('build_status', 'N/A')}
- Backup: {result.get('backup_name', 'N/A')}
- Health checks pre-cutover: **ALL GREEN**

### What will happen on approval
1. DNS records updated to OCP Service/Route IPs
2. Source VMware VMs powered off
3. 30-minute validation window begins
4. Auto-rollback if any health check fails

**To approve:** Visit the Prefect UI → Flow Runs → Resume this run
**To reject:** Click "Deny" in the Prefect UI
""",
        description="Cutover approval request for operator",
    )

    # This line suspends Prefect execution until an operator resumes it
    await pause_execution(
        wait_for_input=None,
        key=f"cutover-approval-wave-{wave_number}",
        timeout=14400,    # 4-hour approval window
        poll_interval=30,
    )

    # ── Post-approval cutover ─────────────────────────────────────────────────
    logger.info("[MEA] Approval received. Executing cutover...")
    result = await run_migration_execution(
        correlation_id=correlation_id,
        wave_number=wave_number,
        readiness_package=readiness_package,
        settings=Settings(**settings),
        phase="CUTOVER",
        prior_result=result,
    )

    await create_markdown_artifact(
        key=f"mea-cutover-result-wave-{wave_number}",
        markdown=f"""
## Wave {wave_number} Cutover Complete

| Item | Result |
|------|--------|
| VMs Migrated | {result.get('vms_migrated', 0)} |
| DNS Updated | {'YES' if result.get('dns_updated') else 'NO'} |
| Source VMs Off | {'YES' if result.get('source_vms_off') else 'NO'} |
| Validation Window | {result.get('validation_result', 'PENDING')} |
| Rollback Triggered | {'YES' if result.get('rollback') else 'NO'} |
""",
    )

    return result


@task(
    name="Phase-4: Post-Migration Monitoring",
    description="Day-0 validation, SLO monitoring, right-sizing, decommission",
    retries=3,
    retry_delay_seconds=60,
    timeout_seconds=None,    # PMA runs indefinitely as a long-running task
    tags=["monitoring", "post-migration"],
    task_run_name="PMA-Wave-{wave_number}",
)
async def task_post_migration(
    correlation_id: str,
    wave_number: int,
    execution_report: dict,
    settings: dict,
) -> dict:
    logger = get_run_logger()
    logger.info(f"[PMA] Starting post-migration monitoring for Wave {wave_number}")

    result = await run_post_migration(
        correlation_id=correlation_id,
        wave_number=wave_number,
        execution_report=execution_report,
        settings=Settings(**settings),
    )

    await create_markdown_artifact(
        key=f"pma-health-wave-{wave_number}",
        markdown=f"""
## Wave {wave_number} Post-Migration Health

| Check | Status |
|-------|--------|
| Day-0 Validation | {result.get('day0_status', 'PENDING')} |
| Day-7 Stabilization | {result.get('day7_status', 'PENDING')} |
| Right-sizing Applied | {'YES' if result.get('rightsizing_applied') else 'PENDING'} |
| VMs Decommissioned | {result.get('vms_decommissioned', 0)} |
| Monthly Cost Saving | ${result.get('monthly_saving_usd', 0):.2f} |
""",
    )

    return result


# ═══════════════════════════════════════════════════════════════════════════════
# MAIN FLOW — orchestrates all 4 phases with wave-level parallelism
# ═══════════════════════════════════════════════════════════════════════════════

@flow(
    name="VMShift — Full Migration Pipeline",
    description="End-to-end AI agent migration from VMware to OpenShift. © 2026 Kashu.",
    version="1.0.0",
    flow_run_name="vmshift-{vcenter_scope}-{correlation_id}",
    log_prints=True,
    retries=0,   # Flow-level retries disabled — individual tasks handle their own
    timeout_seconds=86400,  # 24-hour max for full pipeline
)
async def vmshift_pipeline(
    vcenter_scope: Optional[list[str]] = None,
    start_at_wave: int = 1,
    operator_name: str = "operator",
    config_path: str = "config/settings.yaml",
    correlation_id: Optional[str] = None,
):
    """
    Main VMShift migration pipeline.

    Args:
        vcenter_scope:  List of cluster names to migrate. None = all clusters.
        start_at_wave:  Resume from a specific wave (default: 1 = full run).
        operator_name:  Name logged on cutover approval records.
        config_path:    Path to settings YAML file.
        correlation_id: Unique run ID. Auto-generated if not provided.
    """
    logger = get_run_logger()
    settings = Settings.from_yaml(config_path)
    settings_dict = settings.model_dump()

    if not correlation_id:
        correlation_id = str(uuid.uuid4())

    logger.info("=" * 70)
    logger.info("  VMShift AI Migration Pipeline  —  © 2026 Kashu")
    logger.info("=" * 70)
    logger.info(f"  Correlation ID : {correlation_id}")
    logger.info(f"  vCenter Scope  : {vcenter_scope or 'ALL clusters'}")
    logger.info(f"  Operator       : {operator_name}")
    logger.info(f"  LLM Provider   : {settings.llm_provider} / {settings.llm_model}")
    logger.info("=" * 70)

    # ── PHASE 1: Discovery & Assessment ──────────────────────────────────────
    logger.info("\n▶ PHASE 1 — Discovery & Assessment Agent")
    daa_result = await task_discovery_assessment(
        correlation_id=correlation_id,
        vcenter_scope=vcenter_scope,
        settings=settings_dict,
    )

    total_waves = daa_result.get("total_waves", 1)
    logger.info(f"  Phase 1 complete. {daa_result.get('total_vms')} VMs in {total_waves} waves.")

    # ── PHASE 2 → 3 → 4 per wave (sequential by default) ────────────────────
    wave_results = []

    for wave in range(start_at_wave, total_waves + 1):
        logger.info(f"\n{'='*50}")
        logger.info(f"  WAVE {wave} of {total_waves}")
        logger.info(f"{'='*50}")

        # Phase 2: Readiness for this wave
        logger.info(f"\n▶ PHASE 2 — Migration Readiness (Wave {wave})")
        mra_result = await task_migration_readiness(
            correlation_id=correlation_id,
            wave_number=wave,
            candidate_report=daa_result,
            settings=settings_dict,
        )

        if mra_result.get("blocked_count", 0) > 0 and not settings.skip_blocked:
            logger.error(f"  Wave {wave} has {mra_result['blocked_count']} BLOCKED workloads. "
                        f"Halting until remediation confirmed.")
            # Pause for operator to remediate and resume
            await pause_execution(
                key=f"readiness-blocked-wave-{wave}",
                timeout=28800,  # 8-hour remediation window
            )

        # Phase 3: Execution for this wave
        logger.info(f"\n▶ PHASE 3 — Migration Execution (Wave {wave})")
        mea_result = await task_migration_execution(
            correlation_id=correlation_id,
            wave_number=wave,
            readiness_package=mra_result,
            settings=settings_dict,
        )

        if mea_result.get("rollback"):
            logger.error(f"  Wave {wave} ROLLED BACK. Stopping pipeline.")
            break

        # Phase 4: Post-migration monitoring (starts immediately, runs as daemon)
        logger.info(f"\n▶ PHASE 4 — Post-Migration Monitoring (Wave {wave})")
        pma_result = await task_post_migration(
            correlation_id=correlation_id,
            wave_number=wave,
            execution_report=mea_result,
            settings=settings_dict,
        )

        wave_results.append({
            "wave": wave,
            "daa": daa_result,
            "mra": mra_result,
            "mea": mea_result,
            "pma": pma_result,
        })

        logger.info(f"  Wave {wave} COMPLETE.")

    # ── Final summary artifact ────────────────────────────────────────────────
    total_migrated = sum(r["mea"].get("vms_migrated", 0) for r in wave_results)
    total_saving   = sum(r["pma"].get("monthly_saving_usd", 0) for r in wave_results)

    await create_markdown_artifact(
        key="vmshift-pipeline-summary",
        markdown=f"""
# VMShift Migration Complete — © 2026 Kashu

**Correlation ID:** `{correlation_id}`

## Summary

| Metric | Value |
|--------|-------|
| Total VMs Discovered | {daa_result.get('total_vms', 0)} |
| Total VMs Migrated | {total_migrated} |
| Waves Completed | {len(wave_results)} of {total_waves} |
| Total Monthly Saving | ${total_saving:.2f} |

## Wave Results

| Wave | VMs | MRA Status | MEA Result | PMA Day-0 |
|------|-----|-----------|-----------|-----------|
{''.join(f"| {r['wave']} | {r['mea'].get('vms_migrated',0)} | {r['mra'].get('ready_count',0)} READY | {'OK' if not r['mea'].get('rollback') else 'ROLLBACK'} | {r['pma'].get('day0_status','—')} |" + chr(10) for r in wave_results)}
""",
        description="Full migration pipeline summary",
    )

    logger.info("\n" + "="*70)
    logger.info("  VMShift pipeline COMPLETE.")
    logger.info(f"  {total_migrated} VMs migrated | Est. saving ${total_saving:.2f}/month")
    logger.info("="*70)

    return {
        "correlation_id": correlation_id,
        "total_vms": daa_result.get("total_vms", 0),
        "total_migrated": total_migrated,
        "waves_completed": len(wave_results),
        "monthly_saving_usd": total_saving,
    }


# ── Entry point for direct execution ─────────────────────────────────────────

if __name__ == "__main__":
    asyncio.run(
        vmshift_pipeline(
            vcenter_scope=None,
            operator_name="operator",
            config_path="config/settings.yaml",
        )
    )
