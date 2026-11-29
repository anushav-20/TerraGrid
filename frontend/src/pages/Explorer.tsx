import { useEffect, useMemo, useState, type FormEvent } from "react";
import { CircleMarker, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import { scaleSequential } from "d3-scale";
import { interpolateRdYlGn, interpolateYlOrRd } from "d3-scale-chromatic";
import "leaflet/dist/leaflet.css";
import { fmt, label, post, track, type MapValue, type Metric } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/hooks";
import { MetricSelect } from "../components/MetricControls";
import { Alert, Button, Card, Empty, Field, Spinner, inputClass } from "../components/ui";

// For these metrics a higher value is better, so the colour scale is reversed (green = high).
const HIGHER_IS_BETTER = new Set(["renewable_share", "public_ev_chargers", "broadband_coverage", "transit_ridership",
  "ev_share_new_sales", "green_space_share"]);

interface RegionDetail {
  region: { id: number; name: string; country: string; population: number };
  year: number;
  indicators: { metric: string; category: string; value: number; unit: string }[];
}
interface Comment { id: number; body: string; author: string; created_at: string }

export default function Explorer() {
  const { data: metrics } = useApi<Metric[]>("/api/indicators/metrics");
  const [metric, setMetric] = useState("co2_emissions");
  const [year, setYear] = useState(2025);
  const [selected, setSelected] = useState<number | null>(null);
  const meta = metrics?.find((m) => m.metric === metric);
  const { data: values, loading } = useApi<MapValue[]>(`/api/indicators/map?metric=${metric}&year=${year}`);

  useEffect(() => {
    if (meta && (year > meta.max_year || year < meta.min_year)) setYear(meta.max_year);
  }, [meta, year]);

  const color = useMemo(() => {
    const vals = (values ?? []).map((v) => v.value);
    const [lo, hi] = [Math.min(...vals), Math.max(...vals)];
    return HIGHER_IS_BETTER.has(metric)
      ? scaleSequential(interpolateRdYlGn).domain([lo, hi])
      : scaleSequential(interpolateYlOrRd).domain([lo, hi]);
  }, [values, metric]);

  const sorted = [...(values ?? [])].sort((a, b) => b.value - a.value);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
      <div className="space-y-3">
        <Card>
          <div className="grid gap-3 sm:grid-cols-[1fr_220px]">
            <Field label="Indicator">
              {metrics && <MetricSelect metrics={metrics} value={metric} onChange={(m) => { setMetric(m); track("metric_changed", { metric: m }); }} />}
            </Field>
            <Field label={`Year: ${year}`}>
              <input type="range" className="w-full accent-teal-700" min={meta?.min_year ?? 2018} max={meta?.max_year ?? 2025}
                value={year} onChange={(e) => setYear(Number(e.target.value))} aria-valuetext={String(year)} />
            </Field>
          </div>
        </Card>
        <div className="relative h-[55vh] min-h-80 overflow-hidden rounded-xl border border-slate-200 shadow-sm" aria-label="Map of regions">
          <MapContainer center={[22, 40]} zoom={2} minZoom={2} worldCopyJump className="h-full w-full">
            <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
              url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
            {values?.map((v) => (
              <CircleMarker key={v.region_id} center={[v.lat, v.lng]} radius={selected === v.region_id ? 14 : 10}
                pathOptions={{ color: selected === v.region_id ? "#0f172a" : "#ffffff", weight: 2, fillColor: color(v.value), fillOpacity: 0.9 }}
                eventHandlers={{ click: () => { setSelected(v.region_id); track("map_region_selected", { region_id: v.region_id }); } }}>
                <Tooltip>{v.name}: {fmt(v.value)} {v.unit}</Tooltip>
              </CircleMarker>
            ))}
          </MapContainer>
          {meta && values && values.length > 0 && (
            <div className="absolute bottom-3 left-3 z-[500] rounded-lg bg-white/95 p-2 text-xs shadow">
              <div className="mb-1 font-medium">{label(metric)} ({meta.unit})</div>
              <div className="h-2 w-40 rounded" style={{ background: `linear-gradient(to right, ${[0, 0.25, 0.5, 0.75, 1].map((t) => color(color.domain()[0] + t * (color.domain()[1] - color.domain()[0]))).join(",")})` }} />
              <div className="mt-1 flex justify-between"><span>{fmt(color.domain()[0])}</span><span>{fmt(color.domain()[1])}</span></div>
            </div>
          )}
        </div>
        {/* Accessible, sortable alternative to the map for keyboard and screen-reader users. */}
        <Card title={`Ranking · ${label(metric)} · ${year}`}>
          {loading ? <Spinner /> : (
            <ol className="grid gap-1 text-sm sm:grid-cols-2">
              {sorted.map((v, i) => (
                <li key={v.region_id}>
                  <button onClick={() => setSelected(v.region_id)} className="flex w-full items-center gap-2 rounded px-2 py-1 text-left hover:bg-slate-50">
                    <span className="w-5 text-slate-400">{i + 1}</span>
                    <span className="h-3 w-3 rounded-full" style={{ background: color(v.value) }} aria-hidden />
                    <span className="flex-1">{v.name}</span>
                    <span className="tabular-nums text-slate-700">{fmt(v.value)}</span>
                  </button>
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>
      <aside>{selected ? <RegionPanel id={selected} year={year} /> : <Card><Empty>Select a city on the map or in the ranking to see its indicators.</Empty></Card>}</aside>
    </div>
  );
}

function RegionPanel({ id, year }: { id: number; year: number }) {
  const { can } = useAuth();
  const { data } = useApi<RegionDetail>(`/api/regions/${id}?year=${year}`);
  const comments = useApi<Comment[]>(`/api/regions/${id}/comments`);
  const [body, setBody] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function addComment(e: FormEvent) {
    e.preventDefault();
    try {
      await post(`/api/regions/${id}/comments`, { body });
      setBody("");
      comments.reload();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (!data) return <Card><Spinner /></Card>;
  const byCategory = data.indicators.reduce<Record<string, RegionDetail["indicators"]>>((acc, i) => {
    (acc[i.category] ??= []).push(i);
    return acc;
  }, {});
  return (
    <div className="space-y-3 lg:sticky lg:top-28">
      <Card title={data.region.name}>
        <p className="mb-3 text-sm text-slate-600">{data.region.country} · Population {data.region.population.toLocaleString()} · {data.year}</p>
        {Object.entries(byCategory).map(([cat, items]) => (
          <div key={cat} className="mb-3">
            <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{cat}</h3>
            <dl className="divide-y divide-slate-100 text-sm">
              {items!.map((i) => (
                <div key={i.metric} className="flex justify-between py-1">
                  <dt className="text-slate-600">{label(i.metric)}</dt>
                  <dd className="tabular-nums font-medium">{fmt(i.value)} <span className="text-xs text-slate-500">{i.unit}</span></dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </Card>
      <Card title="Team comments">
        {can("analyst") && (
          <form onSubmit={addComment} className="mb-3 space-y-2">
            <textarea required maxLength={2000} rows={2} className={inputClass} placeholder="Share a finding with your team…"
              value={body} onChange={(e) => setBody(e.target.value)} aria-label="New comment" />
            {error && <Alert>{error}</Alert>}
            <Button type="submit" className="w-full">Post comment</Button>
          </form>
        )}
        {comments.data?.length ? (
          <ul className="space-y-2 text-sm">
            {comments.data.map((c) => (
              <li key={c.id} className="rounded-lg bg-slate-50 p-2">
                <p>{c.body}</p>
                <p className="mt-1 text-xs text-slate-500">{c.author} · {new Date(c.created_at).toLocaleString()}</p>
              </li>
            ))}
          </ul>
        ) : <Empty>No comments yet.</Empty>}
      </Card>
    </div>
  );
}
