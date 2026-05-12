#!/usr/bin/env python3
"""
VMShift CLI — Run and manage the AI migration agents
© 2026 Kashu. All Rights Reserved.

Usage:
  python vmshift.py run-all
  python vmshift.py run-agent DAA --scope Production-Cluster-A
  python vmshift.py approve --correlation-id <ID>
  python vmshift.py status --all
  python vmshift.py deploy          # Deploy flows to Prefect server
"""

import asyncio
import json
import os
import sys
import uuid
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich import box

app = typer.Typer(
    name="vmshift",
    help="VMShift AI Agent Platform CLI  |  © 2026 Kashu",
    rich_markup_mode="rich",
)
console = Console()


def print_banner():
    console.print(Panel.fit(
        "[bold cyan]VMShift AI Agent Platform[/bold cyan]\n"
        "[dim]VMware → OpenShift Migration  |  © 2026 Kashu[/dim]",
        border_style="cyan",
    ))


# ── run-all ──────────────────────────────────────────────────────────────────

@app.command("run-all")
def run_all(
    scope: Optional[str]    = typer.Option(None, "--scope", "-s", help="Cluster filter"),
    operator: str           = typer.Option("operator", "--operator", "-o"),
    config: str             = typer.Option("config/settings.yaml", "--config", "-c"),
    dry_run: bool           = typer.Option(False, "--dry-run", help="Simulate without changes"),
    start_wave: int         = typer.Option(1, "--start-wave"),
):
    """Run the full 4-agent pipeline end-to-end."""
    print_banner()
    correlation_id = str(uuid.uuid4())

    console.print(f"\n[green]Starting full pipeline[/green]")
    console.print(f"  Correlation ID : [cyan]{correlation_id}[/cyan]")
    console.print(f"  Scope          : {scope or 'ALL clusters'}")
    console.print(f"  Operator       : {operator}")
    console.print(f"  Dry run        : {dry_run}")
    console.print(f"  Prefect UI     : [link=http://localhost:4200]http://localhost:4200[/link]\n")

    if dry_run:
        console.print("[yellow]DRY RUN — no production changes will be made[/yellow]\n")
        os.environ["VMSHIFT_DRY_RUN"] = "true"

    # Deploy and run via Prefect
    _run_prefect_flow(
        flow_name="vmshift-pipeline",
        params={
            "vcenter_scope": [scope] if scope else None,
            "start_at_wave": start_wave,
            "operator_name": operator,
            "config_path": config,
            "correlation_id": correlation_id,
        }
    )


# ── run-agent ────────────────────────────────────────────────────────────────

@app.command("run-agent")
def run_agent(
    agent: str              = typer.Argument(..., help="DAA | MRA | MEA | PMA"),
    scope: Optional[str]    = typer.Option(None, "--scope"),
    wave: int               = typer.Option(1, "--wave"),
    input_file: Optional[str] = typer.Option(None, "--input", "-i"),
    output_dir: str         = typer.Option("/tmp/vmshift", "--output", "-o"),
    config: str             = typer.Option("config/settings.yaml", "--config"),
    correlation_id: Optional[str] = typer.Option(None, "--correlation-id"),
):
    """Run a single agent phase independently."""
    print_banner()

    agent = agent.upper()
    valid = ["DAA", "MRA", "MEA", "PMA"]
    if agent not in valid:
        console.print(f"[red]Invalid agent '{agent}'. Choose from: {', '.join(valid)}[/red]")
        raise typer.Exit(1)

    cid = correlation_id or str(uuid.uuid4())
    console.print(f"\n[green]Running {agent}[/green]  |  Wave {wave}  |  ID: [cyan]{cid}[/cyan]\n")

    agent_descriptions = {
        "DAA": "Discovery & Assessment — inventories VMware, maps dependencies, scores MCS",
        "MRA": "Migration Readiness — validates OCP, generates Dockerfiles + manifests",
        "MEA": "Migration Execution — runs MTV/builds, cutover, validation window",
        "PMA": "Post-Migration — monitors health, right-sizes, decommissions VMs",
    }
    console.print(f"  [dim]{agent_descriptions[agent]}[/dim]\n")

    _run_prefect_flow(
        flow_name=f"vmshift-{agent.lower()}-standalone",
        params={
            "correlation_id": cid,
            "wave_number": wave,
            "vcenter_scope": [scope] if scope else None,
            "input_file": input_file,
            "output_dir": output_dir,
            "config_path": config,
        }
    )


# ── approve ──────────────────────────────────────────────────────────────────

@app.command("approve")
def approve_cutover(
    correlation_id: str = typer.Option(..., "--correlation-id", "-id"),
    approver: str       = typer.Option(..., "--approver", "-a"),
    notes: str          = typer.Option("", "--notes"),
):
    """Approve the cutover gate for a paused migration run."""
    print_banner()
    console.print(f"\n[bold yellow]CUTOVER APPROVAL[/bold yellow]")
    console.print(f"  Run ID   : [cyan]{correlation_id}[/cyan]")
    console.print(f"  Approver : {approver}")

    # Call Prefect API to resume the paused flow run
    import httpx
    prefect_api = os.environ.get("PREFECT_API_URL", "http://localhost:4200/api")

    try:
        # Find paused runs matching the correlation_id tag
        resp = httpx.post(
            f"{prefect_api}/flow_runs/filter",
            json={"flow_runs": {"tags": {"all_": [f"correlation:{correlation_id}"]}}},
            timeout=10,
        )
        runs = resp.json()

        if not runs:
            console.print(f"[red]No paused run found for ID: {correlation_id}[/red]")
            console.print("[dim]Use the Prefect UI at http://localhost:4200 to resume manually.[/dim]")
            raise typer.Exit(1)

        for run in runs:
            if run.get("state", {}).get("type") == "Paused":
                run_id = run["id"]
                resume_resp = httpx.post(
                    f"{prefect_api}/flow_runs/{run_id}/resume",
                    json={"key": "cutover-approval", "run_input": {"approver": approver, "notes": notes}},
                    timeout=10,
                )
                if resume_resp.status_code == 200:
                    console.print(f"\n[green]✓ Cutover approved and pipeline resumed.[/green]")
                    console.print(f"  Track at: [link=http://localhost:4200]http://localhost:4200[/link]")
                else:
                    console.print(f"[red]API error: {resume_resp.text}[/red]")

    except httpx.ConnectError:
        console.print("[red]Cannot connect to Prefect server at http://localhost:4200[/red]")
        console.print("[dim]Is docker compose up? Is the Prefect server running?[/dim]")
        raise typer.Exit(1)


# ── status ────────────────────────────────────────────────────────────────────

@app.command("status")
def show_status(
    correlation_id: Optional[str] = typer.Option(None, "--correlation-id"),
    all_runs: bool                = typer.Option(False, "--all", "-a"),
    follow: bool                  = typer.Option(False, "--follow", "-f"),
):
    """Show current status of migration runs."""
    print_banner()
    import httpx
    prefect_api = os.environ.get("PREFECT_API_URL", "http://localhost:4200/api")

    try:
        resp = httpx.get(f"{prefect_api}/flow_runs/?limit=20&sort=START_TIME_DESC", timeout=10)
        runs = resp.json()
    except Exception as e:
        console.print(f"[red]Cannot reach Prefect API: {e}[/red]")
        console.print("Make sure the stack is running: [cyan]docker compose up -d[/cyan]")
        raise typer.Exit(1)

    table = Table(
        title="VMShift Migration Runs",
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
    )
    table.add_column("Plan ID",    style="white")
    table.add_column("State",      style="white")
    table.add_column("Started",    style="dim")
    table.add_column("Duration",   style="dim")
    table.add_column("Tags",       style="dim")

    state_colors = {
        "RUNNING":   "[green]▶ RUNNING[/green]",
        "PAUSED":    "[yellow]⏸ PAUSED (approval)[/yellow]",
        "COMPLETED": "[bold green]✓ COMPLETE[/bold green]",
        "FAILED":    "[red]✗ FAILED[/red]",
        "CANCELLED": "[dim]⊘ CANCELLED[/dim]",
    }

    for run in runs[:15]:
        state = run.get("state", {}).get("type", "UNKNOWN").upper()
        table.add_row(
            run.get("name", "—")[:30],
            state_colors.get(state, state),
            (run.get("start_time") or "")[:16],
            run.get("estimated_run_time", "—"),
            ", ".join(run.get("tags", [])[:3]),
        )

    console.print(table)
    console.print(f"\n[dim]Prefect UI: http://localhost:4200[/dim]")


# ── deploy ────────────────────────────────────────────────────────────────────

@app.command("deploy")
def deploy_flows(
    config: str = typer.Option("config/settings.yaml", "--config"),
):
    """Deploy VMShift flows to the Prefect server (run once after setup)."""
    print_banner()
    console.print("\n[green]Deploying flows to Prefect server...[/green]")

    os.system(
        "prefect deploy flows/vmshift_pipeline.py:vmshift_pipeline "
        "--name vmshift-pipeline "
        "--pool vmshift-pool "
        "--work-queue default "
        "--interval 0"
    )
    console.print("[green]✓ Flows deployed. View at http://localhost:4200[/green]")


# ── validate-connections ──────────────────────────────────────────────────────

@app.command("validate")
def validate_connections(
    config: str = typer.Option("config/settings.yaml", "--config"),
):
    """Validate all service connections before running agents."""
    print_banner()
    console.print("\n[cyan]Validating connections...[/cyan]\n")

    checks = [
        ("Prefect Server",   _check_prefect),
        ("Neo4j",            _check_neo4j),
        ("Kafka",            _check_kafka),
        ("VMware vCenter",   _check_vcenter),
        ("OpenShift API",    _check_ocp),
        ("LLM API",          _check_llm),
    ]

    all_pass = True
    for name, check_fn in checks:
        try:
            ok, msg = check_fn()
            icon = "[green]✓[/green]" if ok else "[red]✗[/red]"
            console.print(f"  {icon}  {name:<20} {msg}")
            if not ok:
                all_pass = False
        except Exception as e:
            console.print(f"  [red]✗[/red]  {name:<20} ERROR: {e}")
            all_pass = False

    console.print()
    if all_pass:
        console.print("[bold green]All connections OK. Ready to run.[/bold green]")
    else:
        console.print("[bold red]Some connections failed. Fix before running agents.[/bold red]")
        raise typer.Exit(1)


def _check_prefect():
    import httpx
    resp = httpx.get("http://localhost:4200/api/health", timeout=5)
    return resp.status_code == 200, f"HTTP {resp.status_code}"

def _check_neo4j():
    import httpx
    resp = httpx.get("http://localhost:7474", timeout=5)
    return resp.status_code in (200, 301), "reachable"

def _check_kafka():
    try:
        import socket
        host, port = os.environ.get("VMSHIFT_KAFKA_BOOTSTRAP", "localhost:9092").split(":")
        s = socket.create_connection((host, int(port)), timeout=3)
        s.close()
        return True, "port open"
    except Exception as e:
        return False, str(e)

def _check_vcenter():
    host = os.environ.get("VMSHIFT_VCENTER_HOST", "")
    if not host:
        return False, "VMSHIFT_VCENTER_HOST not set"
    import httpx, ssl
    try:
        resp = httpx.get(f"https://{host}/sdk", verify=False, timeout=5)
        return resp.status_code in (200, 405), f"HTTP {resp.status_code}"
    except Exception as e:
        return False, str(e)

def _check_ocp():
    url = os.environ.get("VMSHIFT_OCP_API_URL", "")
    if not url:
        return False, "VMSHIFT_OCP_API_URL not set"
    import httpx
    try:
        resp = httpx.get(f"{url}/healthz", verify=False, timeout=5)
        return resp.status_code == 200, f"HTTP {resp.status_code}"
    except Exception as e:
        return False, str(e)

def _check_llm():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True, "ANTHROPIC_API_KEY set"
    if os.environ.get("OPENAI_API_KEY"):
        return True, "OPENAI_API_KEY set"
    return False, "No LLM API key set (ANTHROPIC_API_KEY or OPENAI_API_KEY)"


# ── Internal helper ───────────────────────────────────────────────────────────

def _run_prefect_flow(flow_name: str, params: dict):
    """Trigger a flow run via the Prefect API."""
    import httpx
    prefect_api = os.environ.get("PREFECT_API_URL", "http://localhost:4200/api")

    with Progress(SpinnerColumn(), TextColumn("{task.description}"), console=console) as progress:
        task_id = progress.add_task("Submitting to Prefect...", total=None)
        try:
            resp = httpx.post(
                f"{prefect_api}/deployments/name/{flow_name}/create_flow_run",
                json={"parameters": params},
                timeout=10,
            )
            progress.stop()
            if resp.status_code == 201:
                run_id = resp.json().get("id", "")
                console.print(f"[green]✓ Flow run submitted[/green]  |  ID: [cyan]{run_id}[/cyan]")
                console.print(f"  Track live at: [link=http://localhost:4200]http://localhost:4200/flow-runs/flow-run/{run_id}[/link]")
            else:
                console.print(f"[red]Prefect API error {resp.status_code}: {resp.text[:200]}[/red]")
                console.print("[dim]Is the server running? Try: docker compose up -d[/dim]")
        except httpx.ConnectError:
            progress.stop()
            console.print("[red]Cannot connect to Prefect at http://localhost:4200[/red]")
            console.print("Start the stack first: [cyan]docker compose -f infra/docker-compose.yml up -d[/cyan]")


if __name__ == "__main__":
    app()
