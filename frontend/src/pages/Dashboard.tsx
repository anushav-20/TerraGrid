import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { schemeTableau10 } from "d3-scale-chromatic";
import { api, downloadCsv, fmt, label, post, track, type CompareRow, type Metric, type Region, type TrendPoint } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { MetricSelect, RegionPicker } from "../components/MetricControls";
import { Alert, Button, Card, Empty, Field, inputClass } from "../components/ui";

interface Saved { id: number; name: string; owner: string; config: { metric: string; region_ids: number[]; year: number } }

export default function Dashboard() {
  const { can } = useAuth();
  const { data: metrics } = useApi<Metric[]>("/api/indicators/metrics");
  const { data: regions } = useApi<Region[]>("/api/regions");
  const saved = useApi<Saved[]>("/api/dashboards");
  const [metric, setMetric] = useState("renewable_share");
  const [ids, setIds] = useState<number[]>([]);
  const [year, setYear] = useState(2025);
  const [trend, setTrend] = useState<TrendPoint[]>([]);
  const [compare, setCompare] = useState<CompareRow[]>([]);
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<{ kind: "error" | "success"; text: string } | null>(null);

  useEffect(() => {
    if (regions && ids.length === 0) setIds(regions.filter((r) => ["Bengaluru", "Copenhagen", "London"].includes(r.name)).map((r) => r.id));
  }, [regions, ids.length]);

  useEffect(() => {
    if (!ids.length) return;
    api<TrendPoint[]>(`/api/indicators/trend?metric=${metric}&region_ids=${ids.join(",")}`).then(setTrend);
    api<CompareRow[]>(`/api/indicators/compare?region_ids=${ids.join(",")}&year=${year}`).then(setCompare);
    track("comparison_run", { metric, regions: ids.length });
  }, [metric, ids, year]);

  const names = useMemo(() => [...new Set(trend.map((t) => t.name))], [trend]);
  const series = useMemo(() => {
    const byYear = new Map<number, Record<string, number>>();
    for (const t of trend) byYear.set(t.year, { ...(byYear.get(t.year) ?? { year: t.year }), [t.name]: t.value });
    return [...byYear.values()].sort((a, b) => a.year - b.year);
  }, [trend]);
  const unit = metrics?.find((m) => m.metric === metric)?.unit ?? "";
  const metricRows = compare.filter((c) => c.metric === metric);
  const table = useMemo(() => {
    const allMetrics = [...new Set(compare.map((c) => c.metric))].sort();
    const regionNames = [...new Set(compare.map((c) => c.name))];
    return { allMetrics, regionNames, get: (r: string, m: string) => compare.find((c) => c.name === r && c.metric === m) };
  }, [compare]);

  async function save() {
    try {
      await post("/api/dashboards", { name, config: { metric, region_ids: ids, year } });
      setName("");
      setMsg({ kind: "success", text: "Dashboard saved for your team." });
      saved.reload();
      track("dashboard_saved", { metric });
    } catch (e) {
      setMsg({ kind: "error", text: (e as Error).message });
    }
  }

  function exportReport() {
    downloadCsv(`terragrid-comparison-${year}.csv`, compare.map((c) => ({ region: c.name, metric: c.metric, category: c.category, value: c.value, unit: c.unit, year })));
    track("report_exported", { year });
  }

  return (
    <div className="space-y-4">
      <Card>
        <div className="grid gap-4 md:grid-cols-[260px_140px_1fr]">
          <Field label="Indicator">{metrics && <MetricSelect metrics={metrics} value={metric} onChange={setMetric} />}</Field>
          <Field label="Comparison year">
            <select className={inputClass} value={year} onChange={(e) => setYear(Number(e.target.value))}>
              {[2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018].map((y) => <option key={y}>{y}</option>)}
            </select>
          </Field>
          {regions && <RegionPicker regions={regions} selected={ids} onChange={setIds} />}
        </div>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={`${label(metric)} over time (${unit})`}>
          {series.length ? (
            <ResponsiveContainer width="100%" height={300}>
              <LineChart data={series} margin={{ left: 8, right: 8 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="year" />
                <YAxis tickFormatter={fmt} width={60} />
                <Tooltip formatter={(v: number) => `${fmt(v)} ${unit}`} />
                <Legend />
                {names.map((n, i) => <Line key={n} type="monotone" dataKey={n} stroke={schemeTableau10[i % 10]} strokeWidth={2} dot={false} />)}
              </LineChart>
            </ResponsiveContainer>
          ) : <Empty>Select at least one region.</Empty>}
        </Card>
        <Card title={`${label(metric)} in ${year}`}>
          {metricRows.length ? (
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={metricRows} layout="vertical" margin={{ left: 24 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tickFormatter={fmt} />
                <YAxis type="category" dataKey="name" width={90} />
                <Tooltip formatter={(v: number) => `${fmt(v)} ${unit}`} />
                <Bar dataKey="value" fill="#0f766e" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : <Empty>No data for this year.</Empty>}
        </Card>
      </div>

      <Card title={`Side-by-side comparison · ${year}`} actions={<Button variant="secondary" onClick={exportReport} disabled={!compare.length}>Download CSV report</Button>}>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-sm">
            <thead>
              <tr className="border-b text-left text-slate-500">
                <th scope="col" className="py-2 pr-3 font-medium">Indicator</th>
                {table.regionNames.map((r) => <th key={r} scope="col" className="py-2 pr-3 text-right font-medium">{r}</th>)}
              </tr>
            </thead>
            <tbody>
              {table.allMetrics.map((m) => (
                <tr key={m} className={`border-b border-slate-100 ${m === metric ? "bg-teal-50" : ""}`}>
                  <th scope="row" className="py-1.5 pr-3 text-left font-normal">{label(m)}</th>
                  {table.regionNames.map((r) => {
                    const c = table.get(r, m);
                    return <td key={r} className="py-1.5 pr-3 text-right tabular-nums">{c ? `${fmt(c.value)} ${c.unit}` : "—"}</td>;
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="Saved team dashboards">
        {can("analyst") && (
          <div className="mb-3 flex flex-col gap-2 sm:flex-row">
            <input className={inputClass} placeholder="Name this view, e.g. Renewables – South Asia vs EU" value={name}
              onChange={(e) => setName(e.target.value)} aria-label="Dashboard name" />
            <Button onClick={save} disabled={!name.trim() || !ids.length}>Save current view</Button>
          </div>
        )}
        {msg && <div className="mb-3"><Alert kind={msg.kind}>{msg.text}</Alert></div>}
        {saved.data?.length ? (
          <ul className="flex flex-wrap gap-2">
            {saved.data.map((d) => (
              <li key={d.id}>
                <button className="rounded-lg border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50"
                  onClick={() => { setMetric(d.config.metric); setIds(d.config.region_ids); setYear(d.config.year ?? 2025); }}>
                  {d.name} <span className="text-slate-500">· {d.owner}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : <Empty>No saved dashboards yet.</Empty>}
      </Card>
    </div>
  );
}
