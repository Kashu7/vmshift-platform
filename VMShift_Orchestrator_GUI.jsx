import { useState, useEffect, useCallback, useRef } from "react";

// ── Colour tokens ────────────────────────────────────────────────────────────
const C = {
  bg: "#0A0F1C",
  surface: "#0F1729",
  panel: "#141E35",
  border: "#1E2D4A",
  accent: "#00D4FF",
  accentDim: "#0EA5D4",
  green: "#10B981",
  amber: "#F59E0B",
  red: "#EF4444",
  purple: "#8B5CF6",
  teal: "#14B8A6",
  textPrimary: "#E8F0FF",
  textSecondary: "#7A92B8",
  textMuted: "#3D5276",
};

// ── Simulated data helpers ────────────────────────────────────────────────────
const makePlan = (id) => ({
  correlation_id: id,
  plan_id: `PLAN-20260422-${id.slice(0,8).toUpperCase()}`,
  current_agent: "DAA",
  agent_status: { DAA: "RUNNING", MRA: "PENDING", MEA: "PENDING", PMA: "PENDING" },
  current_wave: 1,
  total_waves: 4,
  human_approval_required: false,
  human_approval_received: false,
  error: null,
  started_at: new Date().toISOString(),
  updated_at: new Date().toISOString(),
  vms_total: 47,
  vms_migrated: 0,
  vms_failed: 0,
});

const AGENT_META = {
  DAA: { label: "Discovery & Assessment", icon: "🔍", color: C.accent },
  MRA: { label: "Migration Readiness",    icon: "✅", color: C.teal },
  MEA: { label: "Migration Execution",    icon: "🚀", color: C.purple },
  PMA: { label: "Post-Migration",         icon: "📊", color: C.green },
};

const SAMPLE_LOGS = [
  { t: "14:00:01", agent: "DAA", level: "INFO",  msg: "Connected to vCenter vcenter.corp.local" },
  { t: "14:00:03", agent: "DAA", level: "INFO",  msg: "Enumerating VMs in cluster Production-Cluster-A" },
  { t: "14:00:07", agent: "DAA", level: "INFO",  msg: "47 VMs discovered. Beginning assessment loop." },
  { t: "14:00:12", agent: "DAA", level: "INFO",  msg: "prod-web-01: MCS=28 [LOW] → Strategy: Replatform" },
  { t: "14:00:18", agent: "DAA", level: "INFO",  msg: "prod-db-01: MCS=71 [HIGH] → Strategy: Rehost (requires architect review)" },
  { t: "14:00:24", agent: "DAA", level: "WARN",  msg: "prod-legacy-01: MCS=87 [CRITICAL] — flagged for human decision" },
  { t: "14:01:05", agent: "DAA", level: "INFO",  msg: "Dependency mapping via vRNI: 23 flows mapped across 15 VMs" },
  { t: "14:01:22", agent: "DAA", level: "INFO",  msg: "Wave plan generated: 4 waves across 47 VMs" },
  { t: "14:01:30", agent: "DAA", level: "INFO",  msg: "Migration Candidate Report exported → /tmp/vmshift/reports/candidate_report.json" },
  { t: "14:01:31", agent: "MRA", level: "INFO",  msg: "Readiness Agent activated. Processing Wave 1 (12 VMs)." },
  { t: "14:01:33", agent: "MRA", level: "INFO",  msg: "Cluster capacity check: CPU headroom 310% ✓  Memory headroom 285% ✓" },
  { t: "14:01:40", agent: "MRA", level: "INFO",  msg: "Generating Dockerfile for prod-web-01 (UBI8/nodejs-18 base)" },
  { t: "14:01:55", agent: "MRA", level: "INFO",  msg: "OCP manifests generated: Deployment, Service, Route, HPA, NetworkPolicy" },
  { t: "14:02:10", agent: "MRA", level: "WARN",  msg: "Image scan prod-web-01: 0 CRITICAL, 2 HIGH CVEs — remediation recommended" },
  { t: "14:02:30", agent: "MRA", level: "INFO",  msg: "MTV Provider configured: vcenter-prod → openshift-mtv" },
  { t: "14:02:45", agent: "MRA", level: "INFO",  msg: "Wave 1 Readiness Scorecard: 11 READY, 1 BLOCKED (CVE)" },
];

const SAMPLE_VMS = [
  { name: "prod-web-01",    os: "RHEL 8.6",  mcs: 28,  strategy: "Replatform", status: "ASSESSED",   wave: 1 },
  { name: "prod-web-02",    os: "RHEL 8.6",  mcs: 31,  strategy: "Replatform", status: "ASSESSED",   wave: 1 },
  { name: "prod-api-01",    os: "Ubuntu 22", mcs: 35,  strategy: "Replatform", status: "ASSESSED",   wave: 1 },
  { name: "prod-db-01",     os: "RHEL 8.6",  mcs: 71,  strategy: "Rehost",     status: "ASSESSED",   wave: 2 },
  { name: "prod-db-02",     os: "RHEL 7.9",  mcs: 68,  strategy: "Rehost",     status: "ASSESSED",   wave: 2 },
  { name: "prod-cache-01",  os: "Ubuntu 20", mcs: 42,  strategy: "Rehost",     status: "ASSESSED",   wave: 2 },
  { name: "prod-mq-01",     os: "RHEL 8.6",  mcs: 55,  strategy: "Rehost",     status: "ASSESSED",   wave: 3 },
  { name: "prod-legacy-01", os: "CentOS 6",  mcs: 87,  strategy: "Retire",     status: "FLAGGED",    wave: 0 },
  { name: "prod-auth-01",   os: "RHEL 9.2",  mcs: 22,  strategy: "Replatform", status: "ASSESSED",   wave: 1 },
  { name: "prod-lb-01",     os: "RHEL 8.6",  mcs: 48,  strategy: "Rehost",     status: "ASSESSED",   wave: 2 },
];

// ── Utility components ────────────────────────────────────────────────────────
const Badge = ({ text, color }) => (
  <span style={{
    padding: "2px 10px", borderRadius: 20, fontSize: 11, fontWeight: 700,
    letterSpacing: "0.05em", textTransform: "uppercase",
    background: color + "22", color: color, border: `1px solid ${color}44`,
  }}>{text}</span>
);

const MCSBar = ({ mcs }) => {
  const color = mcs <= 40 ? C.green : mcs <= 65 ? C.amber : mcs <= 80 ? "#F97316" : C.red;
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
      <div style={{ width: 80, height: 6, background: C.border, borderRadius: 3, overflow: "hidden" }}>
        <div style={{ width: `${mcs}%`, height: "100%", background: color, borderRadius: 3,
          boxShadow: `0 0 6px ${color}88`, transition: "width 0.8s ease" }} />
      </div>
      <span style={{ fontSize: 12, color, fontWeight: 700, fontFamily: "monospace" }}>{mcs}</span>
    </div>
  );
};

const StatusDot = ({ status }) => {
  const colors = {
    RUNNING: C.accent, PENDING: C.textMuted, COMPLETE: C.green,
    FAILED: C.red, BLOCKED: C.red, ASSESSED: C.green, FLAGGED: C.amber,
  };
  const isRunning = status === "RUNNING";
  const color = colors[status] || C.textSecondary;
  return (
    <span style={{ position: "relative", display: "inline-block", width: 10, height: 10 }}>
      <span style={{
        position: "absolute", inset: 0, borderRadius: "50%", background: color,
        animation: isRunning ? "pulse 1.5s infinite" : "none",
        opacity: isRunning ? 0.4 : 0,
      }} />
      <span style={{
        position: "absolute", inset: 0, borderRadius: "50%", background: color,
        boxShadow: `0 0 6px ${color}`,
      }} />
    </span>
  );
};

// ── Agent pipeline step ───────────────────────────────────────────────────────
const AgentStep = ({ id, meta, status, active }) => {
  const statusColors = {
    RUNNING: C.accent, PENDING: C.textMuted, COMPLETE: C.green, FAILED: C.red,
  };
  const sc = statusColors[status] || C.textMuted;
  return (
    <div style={{
      display: "flex", flexDirection: "column", alignItems: "center", gap: 6,
      flex: 1, position: "relative",
    }}>
      <div style={{
        width: 52, height: 52, borderRadius: "50%",
        background: active ? `radial-gradient(circle, ${sc}33, ${sc}11)` : C.panel,
        border: `2px solid ${active ? sc : C.border}`,
        display: "flex", alignItems: "center", justifyContent: "center",
        fontSize: 22, boxShadow: active ? `0 0 20px ${sc}55` : "none",
        transition: "all 0.4s ease",
        animation: status === "RUNNING" ? "glow 2s infinite" : "none",
      }}>{meta.icon}</div>
      <div style={{ textAlign: "center" }}>
        <div style={{ fontSize: 11, fontWeight: 700, color: active ? sc : C.textSecondary,
          letterSpacing: "0.05em", textTransform: "uppercase" }}>{id}</div>
        <div style={{ fontSize: 10, color: C.textMuted, marginTop: 2 }}>{meta.label}</div>
      </div>
      <Badge text={status} color={sc} />
    </div>
  );
};

// ── Main App ──────────────────────────────────────────────────────────────────
export default function VMShiftDashboard() {
  const [tab, setTab] = useState("overview");
  const [runs, setRuns] = useState([]);
  const [selected, setSelected] = useState(null);
  const [logs, setLogs] = useState(SAMPLE_LOGS);
  const [logFilter, setLogFilter] = useState("ALL");
  const [showStartModal, setShowStartModal] = useState(false);
  const [showApproveModal, setShowApproveModal] = useState(false);
  const [startForm, setStartForm] = useState({ scope: "", operator: "operator" });
  const [approveForm, setApproveForm] = useState({ approver: "", notes: "" });
  const [tick, setTick] = useState(0);
  const logRef = useRef(null);

  // Simulate a live run on mount
  useEffect(() => {
    const id = crypto.randomUUID();
    const plan = makePlan(id);
    setRuns([plan]);
    setSelected(plan);
  }, []);

  // Simulate progress
  useEffect(() => {
    const interval = setInterval(() => {
      setTick(t => t + 1);
      setRuns(prev => prev.map(r => {
        if (!r || r.current_agent === "COMPLETE" || r.current_agent === "ERROR") return r;
        const now = new Date().toISOString();
        const newR = { ...r, updated_at: now };

        // Advance vms_migrated slowly
        if (r.vms_migrated < r.vms_total * 0.9) {
          newR.vms_migrated = Math.min(r.vms_total, r.vms_migrated + (Math.random() > 0.7 ? 1 : 0));
        }
        return newR;
      }));
    }, 2000);
    return () => clearInterval(interval);
  }, []);

  // Auto-scroll logs
  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [logs]);

  const currentRun = selected || (runs.length > 0 ? runs[0] : null);

  const handleStart = () => {
    const id = crypto.randomUUID();
    const plan = makePlan(id);
    setRuns(prev => [plan, ...prev]);
    setSelected(plan);
    setShowStartModal(false);
  };

  const handleApprove = () => {
    if (!currentRun) return;
    setRuns(prev => prev.map(r =>
      r.correlation_id === currentRun.correlation_id
        ? { ...r, human_approval_received: true, human_approval_required: false, current_agent: "PMA",
            agent_status: { ...r.agent_status, MEA: "COMPLETE", PMA: "RUNNING" } }
        : r
    ));
    setShowApproveModal(false);
  };

  const stats = {
    total: runs.length,
    running: runs.filter(r => r && !["COMPLETE","ERROR"].includes(r.current_agent)).length,
    completed: runs.filter(r => r && r.current_agent === "COMPLETE").length,
    awaiting: runs.filter(r => r && r.human_approval_required && !r.human_approval_received).length,
  };

  const filteredLogs = logFilter === "ALL" ? logs : logs.filter(l => l.level === logFilter || l.agent === logFilter);

  // ── Render ────────────────────────────────────────────────────────────────
  return (
    <div style={{
      minHeight: "100vh", background: C.bg, color: C.textPrimary,
      fontFamily: "'IBM Plex Mono', 'Courier New', monospace",
      display: "flex", flexDirection: "column",
    }}>
      <style>{`
        @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@300;400;500;600;700&family=Space+Grotesk:wght@400;500;600;700&display=swap');
        * { box-sizing: border-box; margin: 0; padding: 0; }
        ::-webkit-scrollbar { width: 4px; }
        ::-webkit-scrollbar-track { background: ${C.surface}; }
        ::-webkit-scrollbar-thumb { background: ${C.border}; border-radius: 2px; }
        @keyframes pulse { 0%,100%{opacity:0.3;transform:scale(1)} 50%{opacity:0.7;transform:scale(1.8)} }
        @keyframes glow { 0%,100%{box-shadow:0 0 12px ${C.accent}44} 50%{box-shadow:0 0 28px ${C.accent}88} }
        @keyframes scan { 0%{transform:translateY(-100%)} 100%{transform:translateY(100vh)} }
        @keyframes fadeIn { from{opacity:0;transform:translateY(8px)} to{opacity:1;transform:translateY(0)} }
        @keyframes shimmer { 0%{background-position:-200% 0} 100%{background-position:200% 0} }
        .tab-btn:hover { background: ${C.panel} !important; color: ${C.textPrimary} !important; }
        .row-hover:hover { background: ${C.panel}88 !important; }
        .btn-primary:hover { background: ${C.accentDim} !important; transform: translateY(-1px); }
        .btn-approve:hover { background: #059669 !important; }
        .btn-danger:hover { background: #DC2626 !important; }
        .card-hover:hover { border-color: ${C.accent}66 !important; }
      `}</style>

      {/* ── Top scan line ── */}
      <div style={{
        position: "fixed", top: 0, left: 0, right: 0, height: 2,
        background: `linear-gradient(90deg, transparent, ${C.accent}, transparent)`,
        animation: "shimmer 3s infinite linear", backgroundSize: "200% 100%", zIndex: 100,
      }} />

      {/* ── Header ── */}
      <header style={{
        padding: "0 32px", height: 64, display: "flex", alignItems: "center",
        justifyContent: "space-between", background: C.surface,
        borderBottom: `1px solid ${C.border}`,
        position: "sticky", top: 0, zIndex: 50,
      }}>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <div style={{
            width: 36, height: 36, borderRadius: 8,
            background: `linear-gradient(135deg, ${C.accent}33, ${C.purple}33)`,
            border: `1px solid ${C.accent}44`,
            display: "flex", alignItems: "center", justifyContent: "center",
            fontSize: 18,
          }}>⚡</div>
          <div>
            <div style={{ fontFamily: "'Space Grotesk', sans-serif", fontSize: 18, fontWeight: 700, color: C.accent, letterSpacing: "-0.02em" }}>VMShift</div>
            <div style={{ fontSize: 10, color: C.textMuted, letterSpacing: "0.12em", textTransform: "uppercase" }}>AI Migration Platform · © 2026 Kashu</div>
          </div>
        </div>

        {/* Nav tabs */}
        <nav style={{ display: "flex", gap: 4 }}>
          {[
            ["overview", "Overview"],
            ["pipeline",  "Pipeline"],
            ["inventory", "Inventory"],
            ["logs",      "Logs"],
          ].map(([id, label]) => (
            <button key={id} className="tab-btn" onClick={() => setTab(id)} style={{
              padding: "6px 16px", borderRadius: 6, border: "none", cursor: "pointer",
              fontSize: 12, fontFamily: "inherit", fontWeight: 600,
              letterSpacing: "0.04em", textTransform: "uppercase",
              background: tab === id ? `${C.accent}22` : "transparent",
              color: tab === id ? C.accent : C.textSecondary,
              borderBottom: tab === id ? `2px solid ${C.accent}` : "2px solid transparent",
              transition: "all 0.2s",
            }}>{label}</button>
          ))}
        </nav>

        {/* Start button */}
        <button className="btn-primary" onClick={() => setShowStartModal(true)} style={{
          padding: "8px 20px", borderRadius: 8, border: `1px solid ${C.accent}`,
          background: C.accent, color: C.bg, fontSize: 12, fontFamily: "inherit",
          fontWeight: 700, letterSpacing: "0.06em", textTransform: "uppercase",
          cursor: "pointer", transition: "all 0.2s",
        }}>+ New Migration</button>
      </header>

      <main style={{ flex: 1, padding: "28px 32px", maxWidth: 1400, width: "100%", margin: "0 auto" }}>

        {/* ── OVERVIEW TAB ── */}
        {tab === "overview" && (
          <div style={{ animation: "fadeIn 0.3s ease" }}>
            {/* Stat cards */}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 16, marginBottom: 28 }}>
              {[
                { label: "Total Runs",      value: stats.total,     color: C.accent,  icon: "◈" },
                { label: "Active",          value: stats.running,   color: C.purple,  icon: "▶" },
                { label: "Completed",       value: stats.completed, color: C.green,   icon: "✓" },
                { label: "Awaiting Approval", value: stats.awaiting, color: C.amber,  icon: "⚠" },
              ].map(s => (
                <div key={s.label} className="card-hover" style={{
                  background: C.surface, border: `1px solid ${C.border}`,
                  borderRadius: 12, padding: "20px 24px",
                  transition: "border-color 0.2s",
                }}>
                  <div style={{ fontSize: 11, color: C.textSecondary, letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 10 }}>
                    <span style={{ color: s.color, marginRight: 6 }}>{s.icon}</span>{s.label}
                  </div>
                  <div style={{ fontSize: 40, fontWeight: 700, color: s.color, lineHeight: 1,
                    textShadow: `0 0 20px ${s.color}44` }}>{s.value}</div>
                </div>
              ))}
            </div>

            {/* Active runs + approval alerts */}
            <div style={{ display: "grid", gridTemplateColumns: "1fr 380px", gap: 20 }}>
              {/* Runs list */}
              <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, overflow: "hidden" }}>
                <div style={{ padding: "16px 24px", borderBottom: `1px solid ${C.border}`, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                  <span style={{ fontSize: 13, fontWeight: 600, color: C.textPrimary, letterSpacing: "0.04em" }}>MIGRATION RUNS</span>
                  <span style={{ fontSize: 11, color: C.textMuted }}>{runs.length} run{runs.length !== 1 ? "s" : ""}</span>
                </div>
                {runs.length === 0 ? (
                  <div style={{ padding: 40, textAlign: "center", color: C.textMuted, fontSize: 13 }}>
                    No migrations started. Click <strong style={{ color: C.accent }}>+ New Migration</strong> to begin.
                  </div>
                ) : runs.map(r => r && (
                  <div key={r.correlation_id} className="row-hover"
                    onClick={() => { setSelected(r); setTab("pipeline"); }}
                    style={{
                      padding: "16px 24px", borderBottom: `1px solid ${C.border}88`,
                      cursor: "pointer", transition: "background 0.15s",
                      background: selected?.correlation_id === r.correlation_id ? `${C.accent}08` : "transparent",
                    }}>
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
                      <div>
                        <span style={{ fontSize: 13, fontWeight: 600, color: C.textPrimary }}>{r.plan_id}</span>
                        <span style={{ fontSize: 10, color: C.textMuted, marginLeft: 12 }}>{r.correlation_id.slice(0,12)}…</span>
                      </div>
                      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                        <StatusDot status={r.current_agent === "COMPLETE" ? "COMPLETE" : r.current_agent === "ERROR" ? "FAILED" : "RUNNING"} />
                        <Badge
                          text={r.current_agent === "COMPLETE" ? "Complete" : r.current_agent === "ERROR" ? "Error" : r.current_agent}
                          color={r.current_agent === "COMPLETE" ? C.green : r.current_agent === "ERROR" ? C.red : C.accent}
                        />
                      </div>
                    </div>
                    {/* Progress bar */}
                    <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                      <div style={{ flex: 1, height: 4, background: C.border, borderRadius: 2, overflow: "hidden" }}>
                        <div style={{
                          height: "100%", borderRadius: 2,
                          width: `${(r.vms_migrated / r.vms_total) * 100}%`,
                          background: `linear-gradient(90deg, ${C.accent}, ${C.teal})`,
                          transition: "width 1s ease",
                        }} />
                      </div>
                      <span style={{ fontSize: 11, color: C.textMuted, whiteSpace: "nowrap" }}>
                        {r.vms_migrated}/{r.vms_total} VMs
                      </span>
                    </div>
                    {r.human_approval_required && !r.human_approval_received && (
                      <div style={{ marginTop: 8, padding: "6px 10px", background: `${C.amber}15`, border: `1px solid ${C.amber}44`, borderRadius: 6, fontSize: 11, color: C.amber }}>
                        ⚠ Cutover approval required
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {/* MCS distribution */}
              <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, overflow: "hidden" }}>
                <div style={{ padding: "16px 24px", borderBottom: `1px solid ${C.border}` }}>
                  <span style={{ fontSize: 13, fontWeight: 600, color: C.textPrimary, letterSpacing: "0.04em" }}>MCS DISTRIBUTION</span>
                </div>
                <div style={{ padding: "20px 24px", display: "flex", flexDirection: "column", gap: 14 }}>
                  {[
                    { band: "Low (0–40)",      count: 5, color: C.green  },
                    { band: "Medium (41–65)",  count: 3, color: C.amber  },
                    { band: "High (66–80)",    count: 1, color: "#F97316" },
                    { band: "Critical (81+)",  count: 1, color: C.red    },
                  ].map(b => (
                    <div key={b.band}>
                      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 5 }}>
                        <span style={{ fontSize: 11, color: C.textSecondary }}>{b.band}</span>
                        <span style={{ fontSize: 11, fontWeight: 700, color: b.color }}>{b.count} VMs</span>
                      </div>
                      <div style={{ height: 8, background: C.border, borderRadius: 4, overflow: "hidden" }}>
                        <div style={{
                          height: "100%", borderRadius: 4,
                          width: `${(b.count / 10) * 100}%`,
                          background: b.color,
                          boxShadow: `0 0 8px ${b.color}66`,
                          transition: "width 0.8s ease",
                        }} />
                      </div>
                    </div>
                  ))}
                </div>

                {/* Strategy breakdown */}
                <div style={{ padding: "0 24px 20px" }}>
                  <div style={{ fontSize: 11, color: C.textSecondary, marginBottom: 12, letterSpacing: "0.06em", textTransform: "uppercase" }}>Strategy Split</div>
                  <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                    {[
                      { s: "Replatform", n: 4, c: C.accent },
                      { s: "Rehost",     n: 5, c: C.teal },
                      { s: "Retire",     n: 1, c: C.red },
                      { s: "Refactor",   n: 0, c: C.purple },
                    ].map(x => (
                      <div key={x.s} style={{
                        padding: "10px 12px", borderRadius: 8,
                        background: `${x.c}11`, border: `1px solid ${x.c}33`,
                      }}>
                        <div style={{ fontSize: 18, fontWeight: 700, color: x.c }}>{x.n}</div>
                        <div style={{ fontSize: 10, color: C.textSecondary, marginTop: 2 }}>{x.s}</div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* ── PIPELINE TAB ── */}
        {tab === "pipeline" && currentRun && (
          <div style={{ animation: "fadeIn 0.3s ease" }}>
            {/* Run header */}
            <div style={{
              background: C.surface, border: `1px solid ${C.border}`,
              borderRadius: 12, padding: "20px 28px", marginBottom: 20,
            }}>
              <div style={{ display: "flex", alignItems: "flex-start", justifyContent: "space-between" }}>
                <div>
                  <div style={{ fontSize: 11, color: C.textMuted, letterSpacing: "0.08em", textTransform: "uppercase", marginBottom: 4 }}>Migration Plan</div>
                  <div style={{ fontSize: 22, fontWeight: 700, color: C.textPrimary, fontFamily: "'Space Grotesk', sans-serif" }}>{currentRun.plan_id}</div>
                  <div style={{ fontSize: 11, color: C.textMuted, marginTop: 4 }}>ID: {currentRun.correlation_id}</div>
                </div>
                <div style={{ display: "flex", gap: 10 }}>
                  {currentRun.human_approval_required && !currentRun.human_approval_received && (
                    <button className="btn-approve" onClick={() => setShowApproveModal(true)} style={{
                      padding: "10px 20px", borderRadius: 8, border: `1px solid ${C.green}`,
                      background: C.green, color: "#fff", fontSize: 12, fontFamily: "inherit",
                      fontWeight: 700, cursor: "pointer", letterSpacing: "0.06em",
                      animation: "glow 2s infinite", transition: "background 0.2s",
                    }}>⚡ APPROVE CUTOVER</button>
                  )}
                  <button className="btn-danger" onClick={() => {}} style={{
                    padding: "10px 20px", borderRadius: 8, border: `1px solid ${C.red}44`,
                    background: "transparent", color: C.red, fontSize: 12, fontFamily: "inherit",
                    fontWeight: 600, cursor: "pointer", transition: "background 0.2s",
                  }}>🛑 Emergency Stop</button>
                </div>
              </div>

              {/* Wave progress */}
              <div style={{ marginTop: 20, display: "flex", alignItems: "center", gap: 10 }}>
                <span style={{ fontSize: 11, color: C.textMuted }}>Wave {currentRun.current_wave} of {currentRun.total_waves || "?"}</span>
                <div style={{ flex: 1, height: 6, background: C.border, borderRadius: 3, overflow: "hidden" }}>
                  <div style={{
                    height: "100%", borderRadius: 3,
                    width: `${currentRun.total_waves ? (currentRun.current_wave / currentRun.total_waves) * 100 : 25}%`,
                    background: `linear-gradient(90deg, ${C.accent}, ${C.purple})`,
                  }} />
                </div>
                <span style={{ fontSize: 11, color: C.textMuted }}>
                  {currentRun.vms_migrated}/{currentRun.vms_total} VMs
                </span>
              </div>
            </div>

            {/* Agent pipeline */}
            <div style={{
              background: C.surface, border: `1px solid ${C.border}`,
              borderRadius: 12, padding: "28px 32px", marginBottom: 20,
            }}>
              <div style={{ fontSize: 11, color: C.textMuted, letterSpacing: "0.1em", textTransform: "uppercase", marginBottom: 24 }}>Agent Pipeline</div>
              <div style={{ display: "flex", alignItems: "flex-start", gap: 0 }}>
                {Object.entries(AGENT_META).map(([id, meta], i) => (
                  <div key={id} style={{ display: "flex", flex: 1, alignItems: "center" }}>
                    <AgentStep
                      id={id} meta={meta}
                      status={currentRun.agent_status[id]}
                      active={currentRun.agent_status[id] === "RUNNING"}
                    />
                    {i < 3 && (
                      <div style={{
                        width: 40, height: 2, flexShrink: 0, marginBottom: 40,
                        background: currentRun.agent_status[Object.keys(AGENT_META)[i+1]] !== "PENDING"
                          ? `linear-gradient(90deg, ${C.accent}, ${C.teal})`
                          : C.border,
                        transition: "background 0.5s",
                      }} />
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Agent detail cards */}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(2, 1fr)", gap: 16 }}>
              {Object.entries(AGENT_META).map(([id, meta]) => {
                const status = currentRun.agent_status[id];
                const sc = status === "RUNNING" ? meta.color : status === "COMPLETE" ? C.green : status === "FAILED" ? C.red : C.border;
                return (
                  <div key={id} style={{
                    background: C.surface, border: `1px solid ${sc}${status === "PENDING" ? "33" : "55"}`,
                    borderRadius: 12, padding: "18px 22px",
                    opacity: status === "PENDING" ? 0.5 : 1,
                    transition: "all 0.3s",
                  }}>
                    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <span style={{ fontSize: 20 }}>{meta.icon}</span>
                        <div>
                          <div style={{ fontSize: 12, fontWeight: 700, color: sc }}>{id}</div>
                          <div style={{ fontSize: 10, color: C.textMuted }}>{meta.label}</div>
                        </div>
                      </div>
                      <Badge text={status} color={sc} />
                    </div>
                    <div style={{ fontSize: 11, color: C.textSecondary, lineHeight: 1.6 }}>
                      {id === "DAA" && "Inventory VMware estate · Map dependencies · Score MCS · Generate wave plan"}
                      {id === "MRA" && "Validate OCP capacity · Configure MTV · Generate Dockerfiles + manifests · Image scan"}
                      {id === "MEA" && "Velero backup · MTV import · Container build · Cutover + validation window"}
                      {id === "PMA" && "Day-0 validation · SLO monitoring · Right-sizing · Decommission source VMs"}
                    </div>
                    {status === "RUNNING" && (
                      <div style={{ marginTop: 12 }}>
                        <div style={{ height: 3, background: C.border, borderRadius: 2, overflow: "hidden" }}>
                          <div style={{
                            height: "100%", borderRadius: 2,
                            background: `linear-gradient(90deg, ${sc}, ${sc}66)`,
                            animation: "shimmer 1.5s infinite linear",
                            backgroundSize: "200% 100%",
                            width: "60%",
                          }} />
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ── INVENTORY TAB ── */}
        {tab === "inventory" && (
          <div style={{ animation: "fadeIn 0.3s ease" }}>
            <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, overflow: "hidden" }}>
              <div style={{ padding: "16px 24px", borderBottom: `1px solid ${C.border}`, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <span style={{ fontSize: 13, fontWeight: 600, letterSpacing: "0.04em" }}>VM INVENTORY ({SAMPLE_VMS.length})</span>
                <div style={{ display: "flex", gap: 8 }}>
                  {["ALL","Wave 1","Wave 2","Wave 3"].map(f => (
                    <button key={f} style={{
                      padding: "4px 12px", borderRadius: 6, border: `1px solid ${C.border}`,
                      background: "transparent", color: C.textSecondary, fontSize: 11,
                      fontFamily: "inherit", cursor: "pointer",
                    }}>{f}</button>
                  ))}
                </div>
              </div>
              <table style={{ width: "100%", borderCollapse: "collapse" }}>
                <thead>
                  <tr style={{ background: C.panel }}>
                    {["VM Name","OS","MCS Score","Strategy","Wave","Status"].map(h => (
                      <th key={h} style={{ padding: "10px 18px", textAlign: "left", fontSize: 10, color: C.textMuted, letterSpacing: "0.08em", textTransform: "uppercase", fontWeight: 600 }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {SAMPLE_VMS.map((vm, i) => (
                    <tr key={vm.name} className="row-hover" style={{
                      borderBottom: `1px solid ${C.border}44`,
                      transition: "background 0.15s",
                    }}>
                      <td style={{ padding: "12px 18px", fontSize: 12, color: C.textPrimary, fontWeight: 500 }}>{vm.name}</td>
                      <td style={{ padding: "12px 18px", fontSize: 11, color: C.textSecondary }}>{vm.os}</td>
                      <td style={{ padding: "12px 18px" }}><MCSBar mcs={vm.mcs} /></td>
                      <td style={{ padding: "12px 18px" }}>
                        <Badge
                          text={vm.strategy}
                          color={vm.strategy === "Replatform" ? C.accent : vm.strategy === "Rehost" ? C.teal : vm.strategy === "Retire" ? C.red : C.purple}
                        />
                      </td>
                      <td style={{ padding: "12px 18px", fontSize: 12, color: vm.wave === 0 ? C.textMuted : C.textSecondary }}>
                        {vm.wave === 0 ? "—" : `Wave ${vm.wave}`}
                      </td>
                      <td style={{ padding: "12px 18px" }}>
                        <Badge
                          text={vm.status}
                          color={vm.status === "ASSESSED" ? C.green : vm.status === "FLAGGED" ? C.amber : C.textMuted}
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* ── LOGS TAB ── */}
        {tab === "logs" && (
          <div style={{ animation: "fadeIn 0.3s ease" }}>
            <div style={{ background: C.surface, border: `1px solid ${C.border}`, borderRadius: 12, overflow: "hidden" }}>
              <div style={{ padding: "14px 20px", borderBottom: `1px solid ${C.border}`, display: "flex", alignItems: "center", gap: 10 }}>
                <span style={{ fontSize: 13, fontWeight: 600, letterSpacing: "0.04em", flex: 1 }}>AGENT LOG STREAM</span>
                {["ALL","INFO","WARN","ERROR","DAA","MRA","MEA","PMA"].map(f => (
                  <button key={f} onClick={() => setLogFilter(f)} style={{
                    padding: "3px 10px", borderRadius: 5, border: `1px solid ${logFilter === f ? C.accent : C.border}`,
                    background: logFilter === f ? `${C.accent}22` : "transparent",
                    color: logFilter === f ? C.accent : C.textMuted,
                    fontSize: 10, fontFamily: "inherit", cursor: "pointer", fontWeight: 600,
                    letterSpacing: "0.04em",
                  }}>{f}</button>
                ))}
              </div>
              <div ref={logRef} style={{
                height: "calc(100vh - 320px)", overflowY: "auto",
                background: "#060B14", padding: "16px 0",
              }}>
                {filteredLogs.map((log, i) => (
                  <div key={i} style={{
                    display: "flex", gap: 16, padding: "4px 20px",
                    fontSize: 12, lineHeight: 1.5,
                    background: i % 2 === 0 ? "transparent" : "#0A1020",
                  }}>
                    <span style={{ color: C.textMuted, whiteSpace: "nowrap" }}>{log.t}</span>
                    <span style={{
                      width: 32, textAlign: "center", fontWeight: 700, fontSize: 10,
                      color: { DAA: C.accent, MRA: C.teal, MEA: C.purple, PMA: C.green }[log.agent] || C.textMuted,
                    }}>{log.agent}</span>
                    <span style={{
                      width: 36, fontWeight: 700, fontSize: 10,
                      color: log.level === "INFO" ? C.textSecondary : log.level === "WARN" ? C.amber : C.red,
                    }}>{log.level}</span>
                    <span style={{ color: C.textPrimary, flex: 1 }}>{log.msg}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </main>

      {/* ── START MODAL ── */}
      {showStartModal && (
        <div style={{
          position: "fixed", inset: 0, background: "#000000CC",
          display: "flex", alignItems: "center", justifyContent: "center",
          zIndex: 200, animation: "fadeIn 0.2s ease",
        }} onClick={() => setShowStartModal(false)}>
          <div onClick={e => e.stopPropagation()} style={{
            width: 480, background: C.surface, border: `1px solid ${C.border}`,
            borderRadius: 16, padding: 32,
          }}>
            <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 8, fontFamily: "'Space Grotesk', sans-serif" }}>New Migration Run</div>
            <div style={{ fontSize: 12, color: C.textMuted, marginBottom: 24 }}>Configure and start the AI agent pipeline.</div>

            {[
              { label: "vCenter Scope (optional)", key: "scope", placeholder: "e.g. Production-Cluster-A, leave blank for all" },
              { label: "Operator Name", key: "operator", placeholder: "Your name for approval gates" },
            ].map(f => (
              <div key={f.key} style={{ marginBottom: 16 }}>
                <label style={{ fontSize: 11, color: C.textSecondary, letterSpacing: "0.06em", textTransform: "uppercase", display: "block", marginBottom: 6 }}>{f.label}</label>
                <input value={startForm[f.key]} onChange={e => setStartForm(p => ({ ...p, [f.key]: e.target.value }))} placeholder={f.placeholder} style={{
                  width: "100%", padding: "10px 14px", background: C.panel, border: `1px solid ${C.border}`,
                  borderRadius: 8, color: C.textPrimary, fontSize: 12, fontFamily: "inherit",
                  outline: "none",
                }} />
              </div>
            ))}

            <div style={{ display: "flex", gap: 12, marginTop: 24 }}>
              <button onClick={() => setShowStartModal(false)} style={{
                flex: 1, padding: "12px", borderRadius: 8, border: `1px solid ${C.border}`,
                background: "transparent", color: C.textSecondary, fontSize: 12, fontFamily: "inherit", cursor: "pointer",
              }}>Cancel</button>
              <button className="btn-primary" onClick={handleStart} style={{
                flex: 2, padding: "12px", borderRadius: 8, border: "none",
                background: C.accent, color: C.bg, fontSize: 12, fontFamily: "inherit",
                fontWeight: 700, cursor: "pointer", transition: "all 0.2s",
              }}>⚡ Launch Migration Pipeline</button>
            </div>
          </div>
        </div>
      )}

      {/* ── APPROVE MODAL ── */}
      {showApproveModal && (
        <div style={{
          position: "fixed", inset: 0, background: "#000000CC",
          display: "flex", alignItems: "center", justifyContent: "center",
          zIndex: 200, animation: "fadeIn 0.2s ease",
        }} onClick={() => setShowApproveModal(false)}>
          <div onClick={e => e.stopPropagation()} style={{
            width: 480, background: C.surface, border: `1px solid ${C.amber}55`,
            borderRadius: 16, padding: 32,
          }}>
            <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 8, color: C.amber, fontFamily: "'Space Grotesk', sans-serif" }}>⚠ Cutover Approval Required</div>
            <div style={{ fontSize: 12, color: C.textSecondary, marginBottom: 8 }}>
              You are authorizing the cutover for <strong style={{ color: C.textPrimary }}>{currentRun?.plan_id}</strong>.
            </div>
            <div style={{ padding: "12px 16px", background: `${C.red}11`, border: `1px solid ${C.red}33`, borderRadius: 8, marginBottom: 20, fontSize: 11, color: C.textSecondary }}>
              ⚡ This action will: update DNS records, shut down source VMware VMs, and route production traffic to OpenShift. Automatic rollback is active for 30 minutes.
            </div>
            {[
              { label: "Your Name", key: "approver", placeholder: "First Last" },
              { label: "Notes (optional)", key: "notes", placeholder: "Pre-flight checks complete, stakeholders notified..." },
            ].map(f => (
              <div key={f.key} style={{ marginBottom: 14 }}>
                <label style={{ fontSize: 11, color: C.textSecondary, letterSpacing: "0.06em", textTransform: "uppercase", display: "block", marginBottom: 5 }}>{f.label}</label>
                <input value={approveForm[f.key]} onChange={e => setApproveForm(p => ({ ...p, [f.key]: e.target.value }))} placeholder={f.placeholder} style={{
                  width: "100%", padding: "10px 14px", background: C.panel, border: `1px solid ${C.border}`,
                  borderRadius: 8, color: C.textPrimary, fontSize: 12, fontFamily: "inherit", outline: "none",
                }} />
              </div>
            ))}
            <div style={{ display: "flex", gap: 12, marginTop: 20 }}>
              <button onClick={() => setShowApproveModal(false)} style={{
                flex: 1, padding: "12px", borderRadius: 8, border: `1px solid ${C.border}`,
                background: "transparent", color: C.textSecondary, fontSize: 12, fontFamily: "inherit", cursor: "pointer",
              }}>Cancel</button>
              <button className="btn-approve" onClick={handleApprove}
                disabled={!approveForm.approver}
                style={{
                flex: 2, padding: "12px", borderRadius: 8, border: "none",
                background: approveForm.approver ? C.green : C.border, color: "#fff",
                fontSize: 12, fontFamily: "inherit", fontWeight: 700, cursor: approveForm.approver ? "pointer" : "not-allowed",
                transition: "background 0.2s",
              }}>✓ APPROVE CUTOVER</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
