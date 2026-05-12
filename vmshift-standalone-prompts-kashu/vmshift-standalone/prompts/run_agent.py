#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  VMShift — Standalone Agent Runner                                         ║
║  Run ANY single agent independently, no orchestrator required              ║
║  © 2026 Kashu · All Rights Reserved                                        ║
╚══════════════════════════════════════════════════════════════════════════════╝

USAGE:
  python run_agent.py --agent DAA
  python run_agent.py --agent MRA --input /tmp/vmshift/candidate_report.json
  python run_agent.py --agent MEA --wave 1
  python run_agent.py --agent PMA --wave 1 --daemonize

DEMO (fastest, no infrastructure needed):
  python run_agent.py --agent DAA --demo
  python run_agent.py --agent MRA --demo
  python run_agent.py --agent MEA --demo
  python run_agent.py --agent PMA --demo

INSTALL DEPENDENCIES (one-time):
  pip install anthropic langchain langchain-anthropic langgraph rich typer pyyaml pydantic
"""

import asyncio
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.syntax import Syntax
from rich import box
from rich.live import Live
from rich.layout import Layout
from rich.text import Text

app  = typer.Typer(help="VMShift Standalone Agent Runner  |  © 2026 Kashu")
con  = Console()

BANNER = """
[bold cyan]██╗   ██╗███╗   ███╗███████╗██╗  ██╗██╗███████╗████████╗[/bold cyan]
[bold cyan]██║   ██║████╗ ████║██╔════╝██║  ██║██║██╔════╝╚══██╔══╝[/bold cyan]
[bold cyan]██║   ██║██╔████╔██║███████╗███████║██║█████╗     ██║   [/bold cyan]
[bold cyan]╚██╗ ██╔╝██║╚██╔╝██║╚════██║██╔══██║██║██╔══╝     ██║   [/bold cyan]
[bold cyan] ╚████╔╝ ██║ ╚═╝ ██║███████║██║  ██║██║██║        ██║   [/bold cyan]
[bold cyan]  ╚═══╝  ╚═╝     ╚═╝╚══════╝╚═╝  ╚═╝╚═╝╚═╝        ╚═╝   [/bold cyan]
[dim]AI Agent Platform · VMware → OpenShift · © 2026 Kashu[/dim]
"""

AGENT_INFO = {
    "DAA": {
        "name":  "Discovery & Assessment Agent",
        "icon":  "🔍",
        "color": "cyan",
        "desc":  "Inventories VMware VMs, maps dependencies, scores MCS, generates wave plan",
        "time":  "~5 min (demo) / 15–30 min (live)",
        "needs": "vCenter API credentials (or --demo for simulated data)",
        "outputs": ["candidate_report.json", "wave_plan.json", "candidate_report.csv"],
        "prompt_file": "prompts/DAA_standalone.md",
    },
    "MRA": {
        "name":  "Migration Readiness Agent",
        "icon":  "✅",
        "color": "green",
        "desc":  "Validates OCP capacity, generates Dockerfiles + manifests, runs image scan",
        "time":  "~3 min (demo) / 10–20 min (live)",
        "needs": "candidate_report.json from DAA (or --demo)",
        "outputs": ["readiness_scorecard.json", "Dockerfiles/", "ocp_manifests/"],
        "prompt_file": "prompts/MRA_standalone.md",
    },
    "MEA": {
        "name":  "Migration Execution Agent",
        "icon":  "🚀",
        "color": "magenta",
        "desc":  "Runs MTV migration + builds, human cutover gate, validation window",
        "time":  "~4 min (demo) / 45–120 min (live)",
        "needs": "readiness_scorecard.json from MRA (or --demo)",
        "outputs": ["execution_report.json", "cutover_log.json"],
        "prompt_file": "prompts/MEA_standalone.md",
    },
    "PMA": {
        "name":  "Post-Migration Agent",
        "icon":  "📊",
        "color": "yellow",
        "desc":  "Day-0 validation, SLO monitoring, right-sizing, decommission",
        "time":  "~2 min (demo) / Continuous (live)",
        "needs": "execution_report.json from MEA (or --demo)",
        "outputs": ["health_report.json", "rightsizing_recommendations.json"],
        "prompt_file": "prompts/PMA_standalone.md",
    },
}

# ─────────────────────────────────────────────────────────────────────────────
# DEMO DATA — realistic simulated VMware estate (no real infra needed)
# ─────────────────────────────────────────────────────────────────────────────

DEMO_VMS = [
    {"name":"prod-web-01",    "os":"RHEL 8.6",              "cpu":4,  "mem_gb":16, "disk_gb":80,   "snapshots":0, "ha":False, "rdm":False},
    {"name":"prod-web-02",    "os":"RHEL 8.6",              "cpu":4,  "mem_gb":16, "disk_gb":80,   "snapshots":0, "ha":False, "rdm":False},
    {"name":"prod-api-01",    "os":"Ubuntu 22.04 LTS",      "cpu":8,  "mem_gb":32, "disk_gb":120,  "snapshots":1, "ha":False, "rdm":False},
    {"name":"prod-db-01",     "os":"RHEL 8.6",              "cpu":16, "mem_gb":64, "disk_gb":500,  "snapshots":2, "ha":True,  "rdm":False},
    {"name":"prod-db-02",     "os":"RHEL 7.9",              "cpu":16, "mem_gb":64, "disk_gb":500,  "snapshots":2, "ha":True,  "rdm":False},
    {"name":"prod-cache-01",  "os":"Ubuntu 20.04 LTS",      "cpu":4,  "mem_gb":16, "disk_gb":50,   "snapshots":0, "ha":False, "rdm":False},
    {"name":"prod-mq-01",     "os":"RHEL 8.6",              "cpu":8,  "mem_gb":32, "disk_gb":200,  "snapshots":1, "ha":True,  "rdm":False},
    {"name":"prod-auth-01",   "os":"RHEL 9.2",              "cpu":4,  "mem_gb":8,  "disk_gb":60,   "snapshots":0, "ha":False, "rdm":False},
    {"name":"prod-monitor-01","os":"Ubuntu 22.04 LTS",      "cpu":4,  "mem_gb":16, "disk_gb":300,  "snapshots":0, "ha":False, "rdm":False},
    {"name":"prod-legacy-01", "os":"CentOS Linux 6 (Final)","cpu":2,  "mem_gb":8,  "disk_gb":200,  "snapshots":5, "ha":False, "rdm":True},
]

DEMO_FLOWS = {
    "prod-web-01":    [{"target":"prod-db-01","port":5432,"proto":"TCP"},{"target":"prod-cache-01","port":6379,"proto":"TCP"}],
    "prod-web-02":    [{"target":"prod-db-01","port":5432,"proto":"TCP"},{"target":"prod-cache-01","port":6379,"proto":"TCP"}],
    "prod-api-01":    [{"target":"prod-db-01","port":5432,"proto":"TCP"},{"target":"prod-mq-01","port":5672,"proto":"TCP"}],
    "prod-db-01":     [],
    "prod-db-02":     [{"target":"prod-db-01","port":5432,"proto":"TCP"}],
    "prod-cache-01":  [],
    "prod-mq-01":     [],
    "prod-auth-01":   [{"target":"prod-db-02","port":5432,"proto":"TCP"}],
    "prod-monitor-01":[{"target":"prod-db-01","port":5432,"proto":"TCP"},{"target":"prod-api-01","port":8080,"proto":"TCP"}],
    "prod-legacy-01": [{"target":"prod-db-01","port":1521,"proto":"TCP"}],
}

# ─────────────────────────────────────────────────────────────────────────────
# MCS ENGINE
# ─────────────────────────────────────────────────────────────────────────────

def compute_mcs(vm: dict, flows: list) -> dict:
    os_name = vm["os"].lower()
    scores = {}
    # OS
    if any(x in os_name for x in ["rhel 8","rhel 9","ubuntu 20","ubuntu 22","debian"]):
        scores["os"] = 10
    elif any(x in os_name for x in ["rhel 7","centos 7","ubuntu 18"]):
        scores["os"] = 45
    elif any(x in os_name for x in ["windows","centos 6","centos linux 6"]):
        scores["os"] = 80
    else:
        scores["os"] = 55
    # Storage
    if vm.get("rdm"):                    scores["storage"] = 88
    elif vm["disk_gb"] > 1000:           scores["storage"] = 70
    elif vm["disk_gb"] > 500:            scores["storage"] = 45
    else:                                scores["storage"] = 15
    # Network
    scores["network"] = 30 if len(flows) <= 2 else 50 if len(flows) <= 5 else 70
    # App arch — if inbound DB port = it IS a DB
    inbound = {f["port"] for f in flows}
    if {5432,3306,1521,27017,6379,5672} & inbound:
        scores["app"] = 75
    elif len(flows) > 5:                 scores["app"] = 50
    else:                                scores["app"] = 20
    # VMware deps
    if vm.get("ha"):                     scores["vmware"] = 60
    elif vm["snapshots"] >= 3:           scores["vmware"] = 55
    else:                                scores["vmware"] = 15
    # Snapshots
    snap_map = {0:5, 1:25, 2:50}
    scores["snapshots"] = snap_map.get(vm["snapshots"], 80)

    weights = {"os":0.20,"storage":0.20,"network":0.15,"app":0.20,"vmware":0.15,"snapshots":0.10}
    mcs = round(sum(scores[k]*weights[k] for k in scores), 1)

    band  = "LOW" if mcs<=40 else "MEDIUM" if mcs<=65 else "HIGH" if mcs<=80 else "CRITICAL"
    strat = "Replatform" if (mcs<=40 and "windows" not in vm["os"].lower() and not vm.get("rdm")) else \
            "Retire"     if mcs>80 else "Rehost"

    return {"mcs":mcs,"band":band,"strategy":strat,"scores":scores,"review":mcs>=75}

# ─────────────────────────────────────────────────────────────────────────────
# LLM AGENT RUNNER
# ─────────────────────────────────────────────────────────────────────────────

async def run_llm_agent(agent_id: str, user_message: str, demo: bool, settings: dict) -> str:
    """Run a single agent turn using the LLM with the agent's system prompt."""

    prompt_path = Path(__file__).parent / "prompts" / f"{agent_id}_standalone.md"
    if not prompt_path.exists():
        return f"[DEMO] Prompt file not found at {prompt_path}. Run in demo mode."

    system_prompt = prompt_path.read_text()

    # Inject demo/live context
    context_note = (
        "\n\n[DEMO MODE — Use simulated data. Do NOT call real APIs. "
        "Produce realistic output as if the tools returned real results.]\n"
        if demo else
        f"\n\nCorrelation ID: {settings.get('correlation_id','')}\n"
        f"Operator: {settings.get('operator','operator')}\n"
    )

    full_system = system_prompt + context_note

    # Determine LLM provider
    provider = os.environ.get("LLM_PROVIDER", "anthropic").lower()

    if provider == "anthropic":
        try:
            import anthropic
            client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
            response = client.messages.create(
                model=os.environ.get("LLM_MODEL", "claude-sonnet-4-20250514"),
                system=full_system,
                messages=[{"role":"user","content":user_message}],
                max_tokens=4096,
            )
            return response.content[0].text
        except ImportError:
            return "[ERROR] anthropic package not installed. Run: pip install anthropic"
        except Exception as e:
            return f"[ERROR] Anthropic API: {e}"

    elif provider == "openai":
        try:
            import openai  # type: ignore
            from openai import OpenAI
            client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
            response = client.chat.completions.create(
                model=os.environ.get("LLM_MODEL","gpt-4o"),
                messages=[
                    {"role":"system","content":full_system},
                    {"role":"user","content":user_message},
                ],
                max_tokens=4096,
            )
            return response.choices[0].message.content
        except ImportError:
            return "[ERROR] openai package not installed. Run: pip install openai"
        except Exception as e:
            return f"[ERROR] OpenAI API: {e}"

    else:
        return f"[ERROR] Unknown LLM_PROVIDER: {provider}. Set to 'anthropic' or 'openai'."

# ─────────────────────────────────────────────────────────────────────────────
# AGENT RUNNERS
# ─────────────────────────────────────────────────────────────────────────────

async def run_daa(demo: bool, scope: str, output_dir: str, settings: dict):
    con.print(Panel(f"[bold cyan]Agent 1 — Discovery & Assessment[/bold cyan]\n"
                    f"[dim]Scope: {scope or 'ALL clusters'} | Mode: {'DEMO' if demo else 'LIVE'}[/dim]",
                    border_style="cyan"))

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    if demo:
        con.print("\n[cyan]Running in DEMO mode — using simulated VMware estate[/cyan]\n")

        # Show discovery progress
        assessed = []
        with Progress(SpinnerColumn(), TextColumn("{task.description}"),
                      BarColumn(), TextColumn("{task.completed}/{task.total}"),
                      console=con) as prog:
            task = prog.add_task("[cyan]Assessing VMs...", total=len(DEMO_VMS))
            for vm in DEMO_VMS:
                await asyncio.sleep(0.3)
                flows = DEMO_FLOWS.get(vm["name"], [])
                result = compute_mcs(vm, flows)
                assessed.append({**vm, **result, "flows": flows})
                color = "green" if result["band"]=="LOW" else "yellow" if result["band"]=="MEDIUM" else "red"
                prog.console.print(f"  [{color}]{'✓' if result['band']!='CRITICAL' else '⚠'}[/{color}]  "
                                   f"{vm['name']:<22} MCS=[bold {color}]{result['mcs']:>5}[/bold {color}]  "
                                   f"[{color}]{result['band']:<8}[/{color}]  → {result['strategy']}")
                prog.advance(task)

        # Wave plan
        wave1 = [a for a in assessed if a["mcs"]<=40]
        wave2 = [a for a in assessed if 40<a["mcs"]<=65]
        wave3 = [a for a in assessed if 65<a["mcs"]<=80]
        flagged = [a for a in assessed if a["mcs"]>80]

        report = {
            "correlation_id": settings.get("correlation_id","demo-run"),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": {
                "total_vms": len(assessed),
                "assessed": len(assessed),
                "mcs_distribution": {
                    "low":      len(wave1),
                    "medium":   len(wave2),
                    "high":     len(wave3),
                    "critical": len(flagged),
                },
                "strategy_distribution": {
                    "replatform": sum(1 for a in assessed if a["strategy"]=="Replatform"),
                    "rehost":     sum(1 for a in assessed if a["strategy"]=="Rehost"),
                    "retire":     sum(1 for a in assessed if a["strategy"]=="Retire"),
                },
                "recommended_waves": 3,
                "estimated_duration_days": 14,
            },
            "workloads": [
                {
                    "name": a["name"], "os": a["os"],
                    "cpu": a["cpu"], "memory_gb": a["mem_gb"],
                    "disk_gb": a["disk_gb"], "mcs": a["mcs"],
                    "complexity": a["band"], "strategy": a["strategy"],
                    "wave": 1 if a in wave1 else 2 if a in wave2 else 3 if a in wave3 else 0,
                    "dependencies": [f"{f['target']}:{f['port']}/{f['proto']}" for f in a["flows"]],
                    "requires_human_review": a["review"],
                    "risk_flags": (
                        (["EOL operating system"] if "centos 6" in a["os"].lower() or "7.9" in a["os"] else []) +
                        (["RDM disk — MTV extra config required"] if a.get("rdm") else []) +
                        (["HA-protected VM"] if a.get("ha") else []) +
                        ([f"{a['snapshots']} chained snapshots"] if a["snapshots"]>=2 else [])
                    ),
                }
                for a in assessed
            ],
            "wave_plan": [
                {"wave_number":1, "vms":[a["name"] for a in wave1],  "complexity":"LOW",    "estimated_hours": 4},
                {"wave_number":2, "vms":[a["name"] for a in wave2],  "complexity":"MEDIUM", "estimated_hours": 8},
                {"wave_number":3, "vms":[a["name"] for a in wave3],  "complexity":"HIGH",   "estimated_hours":16},
            ],
            "risk_register": [
                {"vm":"prod-legacy-01","risk":"CentOS 6 EOL — no UBI equivalent","severity":"CRITICAL","remediation":"Retire or full refactor to RHEL 9"},
                {"vm":"prod-db-01","risk":"HA-protected VM requires DRS group removal before migration","severity":"HIGH","remediation":"Coordinate with HA admin before MEA wave"},
                {"vm":"prod-db-02","risk":"RHEL 7.9 approaching EOL","severity":"MEDIUM","remediation":"Upgrade to RHEL 8.x before migration"},
            ],
        }

        # Save report
        report_path = out / "candidate_report.json"
        report_path.write_text(json.dumps(report, indent=2))
        (out / "wave_plan.json").write_text(json.dumps(report["wave_plan"], indent=2))

        # Print summary table
        con.print()
        t = Table(title="[bold]Migration Candidate Report — Summary[/bold]", box=box.ROUNDED,
                  border_style="cyan", show_header=True, header_style="bold cyan")
        t.add_column("Wave",       style="bold", width=8)
        t.add_column("VMs",        width=6)
        t.add_column("Strategy Mix",               width=28)
        t.add_column("Est. Duration",              width=14)
        t.add_row("Wave 1", str(len(wave1)),  "Replatform (all containerise)", "4 hours")
        t.add_row("Wave 2", str(len(wave2)),  "Rehost (MTV VM import)",        "8 hours")
        t.add_row("Wave 3", str(len(wave3)),  "Rehost (MTV VM import)",        "16 hours")
        t.add_row("[red]Flagged[/red]", str(len(flagged)), "[red]Retire / human decision[/red]", "—")
        con.print(t)

        con.print(f"\n[green]✓ Report saved:[/green] {report_path}")
        con.print(f"[green]✓ Wave plan:[/green]   {out}/wave_plan.json")
        con.print(f"\n[dim]Next step:[/dim]  python run_agent.py --agent MRA --input {report_path} --demo\n")
        return str(report_path)

    else:
        # LIVE mode — call LLM with full system prompt
        user_msg = f"""
Begin full Discovery & Assessment of the VMware environment.
Scope: {scope or 'ALL clusters'}
Output directory: {output_dir}
Correlation ID: {settings.get('correlation_id','')}

Execute the complete assessment: inventory all VMs, map dependencies via vRNI,
compute MCS for each VM, generate the wave plan, and export the candidate report.
"""
        con.print("[cyan]Calling LLM agent...[/cyan]")
        result = await run_llm_agent("DAA", user_msg, demo=False, settings=settings)
        con.print(Syntax(result, "markdown", theme="monokai", word_wrap=True))
        return result


async def run_mra(demo: bool, input_file: str, wave: int, output_dir: str, settings: dict):
    con.print(Panel(f"[bold green]Agent 2 — Migration Readiness[/bold green]\n"
                    f"[dim]Input: {input_file} | Wave: {wave} | Mode: {'DEMO' if demo else 'LIVE'}[/dim]",
                    border_style="green"))
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    if demo:
        # Load or fake candidate report
        if input_file and Path(input_file).exists():
            report = json.loads(Path(input_file).read_text())
        else:
            con.print("[yellow]No input file — generating demo readiness from built-in data[/yellow]")
            report = {"workloads": [
                {"name":"prod-web-01","os":"RHEL 8.6","cpu":4,"memory_gb":16,"disk_gb":80,"mcs":28,"strategy":"Replatform","wave":1},
                {"name":"prod-web-02","os":"RHEL 8.6","cpu":4,"memory_gb":16,"disk_gb":80,"mcs":31,"strategy":"Replatform","wave":1},
                {"name":"prod-auth-01","os":"RHEL 9.2","cpu":4,"memory_gb":8,"disk_gb":60,"mcs":22,"strategy":"Replatform","wave":1},
            ]}

        wave_vms = [w for w in report.get("workloads",[]) if w.get("wave")==wave or wave==0][:4]
        if not wave_vms:
            wave_vms = report.get("workloads",[])[:4]

        scorecard = []
        with Progress(SpinnerColumn(), TextColumn("{task.description}"),
                      BarColumn(), TextColumn("{task.completed}/{task.total}"), console=con) as prog:
            task = prog.add_task("[green]Processing readiness...", total=len(wave_vms))
            for vm in wave_vms:
                await asyncio.sleep(0.4)
                rs = 85 if vm.get("mcs",50)<=40 else 72 if vm.get("mcs",50)<=65 else 61
                status = "READY" if rs>=60 else "BLOCKED"
                color  = "green" if status=="READY" else "red"
                prog.console.print(f"  [{color}]{'✓' if status=='READY' else '✗'}[/{color}]  "
                                   f"{vm['name']:<22} RS=[bold {color}]{rs}[/bold {color}]  "
                                   f"[{color}]{status}[/{color}]  "
                                   f"{'Dockerfile + manifests generated' if vm.get('strategy')=='Replatform' else 'MTV plan configured'}")
                scorecard.append({**vm, "rs": rs, "status": status,
                    "dockerfile": f"{out}/dockerfiles/{vm['name']}/Dockerfile" if vm.get("strategy")=="Replatform" else None,
                    "manifests":  f"{out}/manifests/{vm['name']}/" if vm.get("strategy")=="Replatform" else None,
                })
                prog.advance(task)

        pkg = {
            "correlation_id": settings.get("correlation_id","demo-run"),
            "wave": wave, "generated_at": datetime.now(timezone.utc).isoformat(),
            "summary": {"ready": sum(1 for s in scorecard if s["status"]=="READY"),
                        "blocked": sum(1 for s in scorecard if s["status"]=="BLOCKED"),
                        "capacity_ok": True, "cve_blocks": 0},
            "workloads": scorecard,
        }

        pkg_path = out / f"readiness_scorecard_wave{wave}.json"
        pkg_path.write_text(json.dumps(pkg, indent=2))

        # Sample Dockerfile output
        (out / "dockerfiles").mkdir(parents=True, exist_ok=True)
        sample_df = out / "dockerfiles" / "prod-web-01_Dockerfile.sample"
        sample_df.write_text(
            "FROM registry.access.redhat.com/ubi8/nodejs-18:latest\n"
            "# © 2026 Kashu — VMShift Generated\n\n"
            "LABEL app.name=\"prod-web-01\" app.migrated-by=\"VMShift\"\n\n"
            "WORKDIR /app\n"
            "RUN useradd -u 1001 -g 0 -d /app appuser && \\\n"
            "    chown -R 1001:0 /app && chmod -R g=u /app\n"
            "COPY --chown=1001:0 . .\n"
            "RUN npm ci --omit=dev\n"
            "USER 1001\n"
            "EXPOSE 8080\n"
            "HEALTHCHECK --interval=30s --timeout=5s CMD curl -f http://localhost:8080/health || exit 1\n"
            "CMD [\"node\", \"server.js\"]\n"
        )

        con.print(f"\n[green]✓ Readiness package:[/green]  {pkg_path}")
        con.print(f"[green]✓ Sample Dockerfile:[/green] {sample_df}")
        con.print(f"\n[bold green]{pkg['summary']['ready']} READY[/bold green]  |  "
                  f"[bold red]{pkg['summary']['blocked']} BLOCKED[/bold red]\n")
        con.print(f"[dim]Next step:[/dim]  python run_agent.py --agent MEA --wave {wave} --input {pkg_path} --demo\n")
        return str(pkg_path)

    else:
        user_msg = f"Process Wave {wave} readiness. Input: {input_file}. Output: {output_dir}. Correlation: {settings.get('correlation_id','')}"
        result = await run_llm_agent("MRA", user_msg, demo=False, settings=settings)
        con.print(Syntax(result, "markdown", theme="monokai", word_wrap=True))
        return result


async def run_mea(demo: bool, input_file: str, wave: int, output_dir: str, settings: dict):
    con.print(Panel(f"[bold magenta]Agent 3 — Migration Execution[/bold magenta]\n"
                    f"[dim]Wave: {wave} | Mode: {'DEMO' if demo else 'LIVE'}[/dim]\n"
                    f"[yellow]⚠  LIVE mode makes real changes to VMware and OpenShift[/yellow]",
                    border_style="magenta"))
    out = Path(output_dir); out.mkdir(parents=True, exist_ok=True)

    if demo:
        stages = [
            ("Stage 0", "Velero backup",              "green",   "pre-migration-wave1-20260422 — COMPLETE"),
            ("Stage 1", "MTV warm migration (VMs)",   "blue",    "4 VMs migrated via CBT — SUCCEEDED"),
            ("Stage 2", "Buildah container builds",   "cyan",    "3 images built & pushed — ALL SUCCEEDED"),
            ("Stage 3", "OCP manifest apply",         "green",   "Deployments, Services, Routes applied"),
            ("Stage 4", "⏸  CUTOVER APPROVAL GATE",  "yellow",  "Simulating operator approval..."),
            ("Stage 5", "DNS update",                 "green",   "ExternalDNS records updated to OCP Route IPs"),
            ("Stage 6", "Source VM shutdown",         "magenta", "3 VMs powered off in vCenter"),
            ("Stage 7", "Validation window (30 min)", "green",   "All health checks PASSING — migration COMPLETE"),
        ]
        with Progress(SpinnerColumn(), TextColumn("{task.description}"),
                      BarColumn(bar_width=30), console=con) as prog:
            t = prog.add_task("[magenta]Executing migration...", total=len(stages))
            for stage, name, color, result_msg in stages:
                await asyncio.sleep(0.5 if stage != "Stage 7" else 1.0)
                prog.console.print(f"  [bold {color}]{stage}[/bold {color}]  {name:<36} → {result_msg}")
                prog.advance(t)

        report = {
            "correlation_id": settings.get("correlation_id","demo-run"),
            "wave": wave, "completed_at": datetime.now(timezone.utc).isoformat(),
            "vms_migrated": 7, "vms_rolled_back": 0,
            "backup_name": "pre-migration-wave1-20260422",
            "cutover_approved_by": "Demo Operator",
            "validation_result": "PASSED",
            "rollback": False,
            "workloads": [
                {"name":"prod-web-01","state":"MIGRATED","ocp_deployment":"prod-web-01","namespace":"migration-waves"},
                {"name":"prod-web-02","state":"MIGRATED","ocp_deployment":"prod-web-02","namespace":"migration-waves"},
                {"name":"prod-auth-01","state":"MIGRATED","ocp_deployment":"prod-auth-01","namespace":"migration-waves"},
            ],
        }
        rep_path = out / f"execution_report_wave{wave}.json"
        rep_path.write_text(json.dumps(report, indent=2))

        con.print(f"\n[bold green]✓ Wave {wave} MIGRATED SUCCESSFULLY[/bold green]")
        con.print(f"[green]✓ Execution report:[/green] {rep_path}")
        con.print(f"\n[dim]Next step:[/dim]  python run_agent.py --agent PMA --wave {wave} --input {rep_path} --demo\n")
        return str(rep_path)

    else:
        user_msg = f"Execute Wave {wave} migration. Input: {input_file}. Operator: {settings.get('operator','operator')}. Correlation: {settings.get('correlation_id','')}"
        result = await run_llm_agent("MEA", user_msg, demo=False, settings=settings)
        con.print(Syntax(result, "markdown", theme="monokai", word_wrap=True))
        return result


async def run_pma(demo: bool, input_file: str, wave: int, output_dir: str, settings: dict):
    con.print(Panel(f"[bold yellow]Agent 4 — Post-Migration Monitoring[/bold yellow]\n"
                    f"[dim]Wave: {wave} | Mode: {'DEMO' if demo else 'LIVE'}[/dim]",
                    border_style="yellow"))
    out = Path(output_dir); out.mkdir(parents=True, exist_ok=True)

    if demo:
        checks = [
            ("Day-0", "Pod readiness",      "green",  "All pods Running+Ready (3/3)"),
            ("Day-0", "HTTP health",        "green",  "HTTP 200 from all 3 endpoints"),
            ("Day-0", "DB connectivity",    "green",  "PostgreSQL connection pool healthy"),
            ("Day-0", "Error rate",         "green",  "0.02% error rate < 1% threshold"),
            ("Day-0", "Latency (p99)",      "green",  "142ms vs 155ms baseline — WITHIN 130%"),
            ("Day-7", "CPU right-sizing",   "yellow", "prod-web-01: 500m→310m (−38%) — $47/mo saving"),
            ("Day-7", "Memory right-sizing","yellow", "prod-web-01: 512Mi→400Mi (−22%) — $18/mo saving"),
            ("Day-7", "RHACS policy",       "green",  "0 CRITICAL violations, 1 HIGH (acknowledged)"),
            ("Decom", "Traffic verify",     "green",  "0 flows to source VMs in last 48h"),
            ("Decom", "VM decommission",    "magenta","3 VMs renamed DECOM-*, moved to /Decommissioned"),
        ]
        with Progress(SpinnerColumn(), TextColumn("{task.description}"),
                      BarColumn(bar_width=28), console=con) as prog:
            t = prog.add_task("[yellow]Running post-migration checks...", total=len(checks))
            for phase, check, color, msg in checks:
                await asyncio.sleep(0.35)
                prog.console.print(f"  [bold {color}]{phase:<8}[/bold {color}]  {check:<28} → {msg}")
                prog.advance(t)

        report = {
            "correlation_id": settings.get("correlation_id","demo-run"),
            "wave": wave, "generated_at": datetime.now(timezone.utc).isoformat(),
            "day0_status": "PASSED", "day7_status": "PASSED",
            "rightsizing_applied": True,
            "vms_decommissioned": 3,
            "monthly_saving_usd": 65.0,
            "rhacs_violations": {"critical":0,"high":1,"medium":3},
            "workloads": [
                {"name":"prod-web-01","health":"GREEN","cpu_saving_pct":38,"mem_saving_pct":22},
                {"name":"prod-web-02","health":"GREEN","cpu_saving_pct":35,"mem_saving_pct":19},
                {"name":"prod-auth-01","health":"GREEN","cpu_saving_pct":42,"mem_saving_pct":28},
            ],
        }
        rep_path = out / f"health_report_wave{wave}.json"
        rep_path.write_text(json.dumps(report, indent=2))

        con.print(f"\n[bold green]✓ Post-migration complete[/bold green]  |  "
                  f"[green]3 VMs decommissioned[/green]  |  "
                  f"[yellow]$65/month saved[/yellow]")
        con.print(f"[green]✓ Health report:[/green] {rep_path}\n")
        return str(rep_path)

    else:
        user_msg = f"Begin post-migration monitoring for Wave {wave}. Input: {input_file}. Correlation: {settings.get('correlation_id','')}"
        result = await run_llm_agent("PMA", user_msg, demo=False, settings=settings)
        con.print(Syntax(result, "markdown", theme="monokai", word_wrap=True))
        return result

# ─────────────────────────────────────────────────────────────────────────────
# CLI COMMANDS
# ─────────────────────────────────────────────────────────────────────────────

@app.command()
def run(
    agent:       str            = typer.Option(...,  "--agent",  "-a",  help="DAA | MRA | MEA | PMA"),
    demo:        bool           = typer.Option(False,"--demo",   "-d",  help="Run with simulated data (no real infra needed)"),
    input_file:  Optional[str]  = typer.Option(None, "--input",  "-i",  help="Input JSON from previous agent"),
    wave:        int            = typer.Option(1,    "--wave",   "-w",  help="Migration wave number"),
    scope:       Optional[str]  = typer.Option(None, "--scope",  "-s",  help="vCenter cluster scope (DAA only)"),
    output_dir:  str            = typer.Option("/tmp/vmshift", "--output", "-o"),
    operator:    str            = typer.Option("operator",     "--operator"),
    daemonize:   bool           = typer.Option(False,"--daemonize",     help="Run PMA continuously (PMA only)"),
):
    """Run a single VMShift agent independently."""

    con.print(BANNER)

    agent = agent.upper()
    if agent not in AGENT_INFO:
        con.print(f"[red]Unknown agent '{agent}'. Choose: DAA MRA MEA PMA[/red]")
        raise typer.Exit(1)

    info = AGENT_INFO[agent]
    con.print(Panel(
        f"[bold]Running:[/bold] {info['icon']} {info['name']}\n"
        f"[dim]{info['desc']}[/dim]\n\n"
        f"[bold]Mode:[/bold]    {'[yellow]DEMO (simulated data)[/yellow]' if demo else '[green]LIVE[/green]'}\n"
        f"[bold]Est time:[/bold] {info['time']}",
        title="[bold cyan]VMShift Agent Launcher[/bold cyan]",
        border_style="cyan",
    ))

    if not demo:
        # Check required env vars
        missing = []
        if not os.environ.get("ANTHROPIC_API_KEY") and not os.environ.get("OPENAI_API_KEY"):
            missing.append("ANTHROPIC_API_KEY or OPENAI_API_KEY")
        if agent in ("DAA",) and not os.environ.get("VCENTER_HOST"):
            missing.append("VCENTER_HOST, VCENTER_USER, VCENTER_PASS")
        if agent in ("MRA","MEA","PMA") and not os.environ.get("OCP_API_URL"):
            missing.append("OCP_API_URL, OCP_TOKEN")
        if missing:
            con.print(f"\n[red]Missing environment variables:[/red]")
            for m in missing:
                con.print(f"  [red]✗[/red]  {m}")
            con.print(f"\n[yellow]Tip: add --demo to run without real infrastructure[/yellow]")
            raise typer.Exit(1)

    settings = {
        "correlation_id": str(uuid.uuid4()),
        "operator": operator,
        "output_dir": output_dir,
    }

    runners = {"DAA": run_daa, "MRA": run_mra, "MEA": run_mea, "PMA": run_pma}
    asyncio.run(runners[agent](demo, input_file or "", wave, output_dir, settings))


@app.command("list")
def list_agents():
    """Show all available agents with descriptions."""
    con.print(BANNER)
    t = Table(title="[bold cyan]VMShift Agents[/bold cyan]", box=box.ROUNDED,
              border_style="cyan", show_header=True, header_style="bold cyan")
    t.add_column("Agent", style="bold", width=6)
    t.add_column("Name",                 width=28)
    t.add_column("Description",          width=40)
    t.add_column("Est. Time (Demo)",     width=18)
    for aid, info in AGENT_INFO.items():
        t.add_column("")  if False else None
        t.add_row(f"{info['icon']} {aid}", info["name"], info["desc"], info["time"].split("/")[0].strip())
    con.print(t)
    con.print("\n[bold]Quick demo commands:[/bold]")
    for aid in AGENT_INFO:
        con.print(f"  python run_agent.py run --agent {aid} --demo")
    con.print()


@app.command("demo-all")
def demo_all(output_dir: str = typer.Option("/tmp/vmshift","--output")):
    """Run all 4 agents end-to-end in demo mode (no infrastructure needed)."""
    con.print(BANNER)
    con.print(Panel("[bold cyan]Full Pipeline Demo — All 4 Agents[/bold cyan]\n"
                    "[dim]Running with simulated data. No VMware or OCP required.[/dim]",
                    border_style="cyan"))
    settings = {"correlation_id": str(uuid.uuid4()), "operator": "demo-operator", "output_dir": output_dir}

    async def _run_all():
        daa_out = await run_daa(True, None, output_dir, settings)
        await asyncio.sleep(0.3)
        mra_out = await run_mra(True, daa_out, 1, output_dir, settings)
        await asyncio.sleep(0.3)
        mea_out = await run_mea(True, mra_out, 1, output_dir, settings)
        await asyncio.sleep(0.3)
        await run_pma(True, mea_out, 1, output_dir, settings)
        con.print(Panel(
            "[bold green]FULL PIPELINE DEMO COMPLETE[/bold green]\n\n"
            f"[green]✓[/green] Candidate report:    {output_dir}/candidate_report.json\n"
            f"[green]✓[/green] Readiness scorecard: {output_dir}/readiness_scorecard_wave1.json\n"
            f"[green]✓[/green] Execution report:    {output_dir}/execution_report_wave1.json\n"
            f"[green]✓[/green] Health report:       {output_dir}/health_report_wave1.json\n\n"
            "[dim]© 2026 Kashu · VMShift AI Agent Platform[/dim]",
            border_style="green", title="[bold green]Demo Complete[/bold green]"
        ))

    asyncio.run(_run_all())


if __name__ == "__main__":
    app()
