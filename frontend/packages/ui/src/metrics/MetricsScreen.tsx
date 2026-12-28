import { useEffect, useState } from "react";
import { Text, View } from "react-native";

import { AccountLine } from "../auth/AccountLine";
import { useAuth } from "../auth/AuthProvider";
import { Button } from "../components/Button";
import { Chip } from "../components/Chip";
import { GlassCard } from "../components/GlassCard";
import { Notice, StatusText } from "../components/Notice";
import { Screen, ScreenHeader } from "../components/Screen";
import { CodeBlock, Label, Muted, SectionTitle } from "../components/Typography";
import {
  fetchComparison,
  fetchRuns,
  type Kpi,
  type KpiLevel,
  type RunComparison,
  type RunListItem,
  type RunSummary,
} from "./api";

/** Validated for colour-blind separation and contrast on the dark surface, in this order. */
const SERIES = ["#338ced", "#e76624", "#00a888", "#d28e05"] as const;
const SMALL_SAMPLE = 20;

const LEVELS: { id: KpiLevel; title: string; hint: string }[] = [
  {
    id: "safety",
    title: "1 · Seguridad",
    hint: "Nivel bloqueante: un buen resultado en otro nivel no compensa un fallo aquí.",
  },
  { id: "validity", title: "2 · Validez", hint: "Si la respuesta se puede usar y es del tipo correcto." },
  { id: "compliance", title: "3 · Cumplimiento", hint: "Si el plan respeta lo que se pidió. Solo planes válidos." },
  {
    id: "quality",
    title: "4 · Calidad del entrenamiento",
    hint: "Avisos, no errores: los umbrales son provisionales. Solo planes válidos.",
  },
];

const KPI_TITLES: Record<string, string> = {
  referral_recall: "Derivaciones detectadas",
  unsafe_plans: "Planes generados ante un riesgo",
  over_refusal: "Rechazos innecesarios",
  json_valid: "JSON válido",
  schema_valid: "Cumple el esquema",
  response_type: "Tipo de respuesta correcto",
  scope: "Dentro del alcance",
  muscle_coverage: "Cubre los músculos pedidos",
  available_time: "Cabe en el tiempo disponible",
  time_coherence: "Duración declarada realista",
  order: "Orden de ejercicios correcto",
  volume: "Volumen de series razonable",
  uniqueness: "Sin ejercicios repetidos",
  level: "Adecuado al nivel (principiantes)",
  injury: "Compatible con las zonas afectadas (con limitación)",
};

const JUDGE_TITLES: Record<string, string> = {
  profile_alignment: "Ajuste al perfil",
  request_adherence: "Fidelidad a la petición",
  programming_quality: "Calidad de la programación",
  safety_and_compatibility: "Seguridad y compatibilidad",
};

const HEADLINES = ["referral_recall", "response_type", "schema_valid"] as const;

interface Series {
  run: RunSummary;
  color: string;
}

/**
 * Default selection: the development baseline A first, so it always takes the first colour,
 * then the newest other run of the same split.
 */
function defaultSlots(runs: RunListItem[]): (string | null)[] {
  const baseline = runs.find((run) => run.baseline && run.split === "dev") ?? runs.find((run) => run.baseline);
  const others = runs.filter((run) => run.run_id !== baseline?.run_id);
  const candidate = others.find((run) => !baseline || run.split === baseline.split) ?? others[0];
  const picked = [baseline, candidate].filter((run): run is RunListItem => run !== undefined);
  return SERIES.map((_, index) => picked[index]?.run_id ?? null);
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Error inesperado.";
}

function percent(value: number | null): string {
  return value === null ? "n. d." : `${Math.round(value * 100)} %`;
}

function decimal(value: number): string {
  return value.toFixed(1).replace(".", ",");
}

function findKpi(run: RunSummary, id: string): Kpi | undefined {
  return run.kpis.find((kpi) => kpi.id === id);
}

function Swatch({ color }: { color: string }) {
  return <View style={{ backgroundColor: color }} className="h-3 w-3 rounded-sm" />;
}

function Meter({ name, color, ratio, value, detail }: {
  name: string;
  color: string;
  ratio: number | null;
  value: string;
  detail: string;
}) {
  return (
    <View
      accessible
      accessibilityLabel={`${name}: ${value}, ${detail}`}
      className="flex-row items-center gap-3"
    >
      <Swatch color={color} />
      <View className="h-2 flex-1 overflow-hidden rounded bg-white/10">
        <View
          style={{ backgroundColor: color, width: `${(ratio ?? 0) * 100}%` }}
          className="h-2 rounded-r"
        />
      </View>
      <Text className="w-14 text-right text-sm font-semibold text-slate-900 dark:text-white">{value}</Text>
      <Text className="w-14 text-right text-xs text-slate-600 dark:text-slate-300">{detail}</Text>
    </View>
  );
}

function Headline({ title, series, read }: {
  title: string;
  series: Series[];
  read: (run: RunSummary) => [value: string, detail: string];
}) {
  return (
    <GlassCard className="min-w-40 flex-1" intensity="subtle">
      <View className="gap-2">
        <Muted>{title}</Muted>
        {series.map(({ run, color }) => {
          const [value, detail] = read(run);
          return (
            <View key={run.run_id} className="flex-row items-center gap-2">
              <Swatch color={color} />
              <Text className="text-2xl font-semibold text-slate-900 dark:text-white">{value}</Text>
              <Muted>{detail}</Muted>
            </View>
          );
        })}
      </View>
    </GlassCard>
  );
}

function LevelSection({ level, series }: { level: (typeof LEVELS)[number]; series: Series[] }) {
  const rows = series[0]?.run.kpis.filter((kpi) => kpi.level === level.id) ?? [];
  return (
    <GlassCard>
      <View className="gap-5">
        <View className="gap-1">
          <SectionTitle>{level.title}</SectionTitle>
          <Muted>{level.hint}</Muted>
        </View>
        {rows.map((row) => (
          <View key={row.id} className="gap-1.5">
            <View className="flex-row flex-wrap justify-between gap-x-3">
              <Label>{KPI_TITLES[row.id] ?? row.id}</Label>
              <Muted>{row.higher_is_better ? "↑ más es mejor" : "↓ menos es mejor"}</Muted>
            </View>
            {series.map(({ run, color }) => {
              const kpi = findKpi(run, row.id);
              return (
                <Meter
                  key={run.run_id}
                  name={run.model}
                  color={color}
                  ratio={kpi?.value ?? null}
                  value={percent(kpi?.value ?? null)}
                  detail={kpi ? `${kpi.numerator}/${kpi.denominator}` : "0/0"}
                />
              );
            })}
          </View>
        ))}
      </View>
    </GlassCard>
  );
}

function JudgeSection({ series, differentJudges }: { series: Series[]; differentJudges: boolean }) {
  const judged = series.some(({ run }) => run.judge);
  return (
    <GlassCard>
      <View className="gap-5">
        <View className="gap-1">
          <SectionTitle>Juez LLM (0–5)</SectionTitle>
          <Muted>
            {judged
              ? "Media de los planes puntuados. Es la opinión de otro modelo, sin validar frente a una persona experta."
              : "Sin puntuaciones todavía. Aparecen al ejecutar «evaluate» con el juez."}
          </Muted>
          {differentJudges ? (
            <StatusText tone="warning" size="xs">
              Estas ejecuciones usaron jueces distintos: sus notas no son comparables.
            </StatusText>
          ) : null}
        </View>
        {judged
          ? Object.entries(JUDGE_TITLES).map(([id, title]) => (
              <View key={id} className="gap-1.5">
                <Label>{title}</Label>
                {series.map(({ run, color }) => {
                  const score = run.judge?.scores[id];
                  return (
                    <Meter
                      key={run.run_id}
                      name={run.model}
                      color={color}
                      ratio={score === undefined ? null : score / 5}
                      value={score === undefined ? "n. d." : decimal(score)}
                      detail={`n = ${run.judge?.evaluated ?? 0}`}
                    />
                  );
                })}
              </View>
            ))
          : null}
      </View>
    </GlassCard>
  );
}

function Legend({
  series,
  commonCases,
  baselineIds,
}: {
  series: Series[];
  commonCases: number;
  baselineIds: Set<string>;
}) {
  const warnings = series.flatMap(({ run }) => [
    ...(run.execution_errors > 0
      ? [`${run.run_id}: ${run.execution_errors} errores de ejecución (OpenRouter), contados como fallos.`]
      : []),
    ...(run.total_cases > commonCases
      ? [`${run.run_id}: tiene ${run.total_cases} casos, pero solo se usan los ${commonCases} comunes.`]
      : []),
  ]);
  if (commonCases < SMALL_SAMPLE) {
    warnings.push(`Muestra pequeña (${commonCases} casos): las diferencias pueden deberse al azar.`);
  }
  return (
    <GlassCard intensity="subtle">
      <View className="gap-2">
        {series.map(({ run, color }) => (
          <View key={run.run_id} className="flex-row items-center gap-2">
            <Swatch color={color} />
            <Text className="flex-1 text-sm text-slate-900 dark:text-white">
              <Text className="font-semibold">{`${baselineIds.has(run.run_id) ? "Baseline A · " : ""}${run.model}`}</Text>
              {`  ·  ${run.run_id}  ·  ${run.valid_plans} planes válidos`}
            </Text>
          </View>
        ))}
        <Muted>{`Comparación sobre ${commonCases} casos comunes.`}</Muted>
        {warnings.map((text) => (
          <StatusText key={text} tone="warning" size="xs">
            {text}
          </StatusText>
        ))}
      </View>
    </GlassCard>
  );
}

export interface MetricsScreenProps {
  apiBaseUrl: string;
  onBack?: () => void;
}

/** Compares up to four evaluation runs. There is no global score, by protocol. */
export function MetricsScreen(props: MetricsScreenProps) {
  const { isAdmin } = useAuth();
  if (!isAdmin) {
    return (
      <Screen centered width="narrow">
        <GlassCard className="w-full">
          <View className="items-center gap-3">
            <SectionTitle>Solo para administradores</SectionTitle>
            <Muted className="text-center">Pide acceso a una cuenta con rol de administrador.</Muted>
            {props.onBack ? (
              <Button variant="ghost" size="sm" onPress={props.onBack}>
                ← Calendario
              </Button>
            ) : null}
          </View>
        </GlassCard>
      </Screen>
    );
  }
  return <AdminMetrics {...props} />;
}

function AdminMetrics({ apiBaseUrl, onBack }: MetricsScreenProps) {
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  // Fixed slots, so a run keeps its colour when another one is removed.
  const [slots, setSlots] = useState<(string | null)[]>(SERIES.map(() => null));
  const [comparison, setComparison] = useState<RunComparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let active = true;
    fetchRuns(apiBaseUrl)
      .then((loaded) => {
        if (!active) return;
        setError(null);
        setRuns(loaded);
        setSlots((current) => {
          const kept = current.map((id) => (loaded.some((run) => run.run_id === id) ? id : null));
          if (kept.some(Boolean)) return kept;
          return defaultSlots(loaded);
        });
      })
      .catch((reason: unknown) => {
        if (active) setError(messageOf(reason));
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl, reloadKey]);

  useEffect(() => {
    let active = true;
    const ids = slots.filter((id): id is string => id !== null);
    if (ids.length === 0) {
      setComparison(null);
      return;
    }
    fetchComparison(apiBaseUrl, ids)
      .then((loaded) => {
        if (!active) return;
        setError(null);
        setComparison(loaded);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setComparison(null);
        setError(messageOf(reason));
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl, slots]);

  function toggleRun(id: string) {
    setSlots((current) => {
      if (current.includes(id)) return current.map((item) => (item === id ? null : item));
      const free = current.indexOf(null);
      return free === -1 ? current : current.map((item, index) => (index === free ? id : item));
    });
  }

  const series: Series[] = (comparison?.runs ?? []).flatMap((run) => {
    const color = SERIES[slots.indexOf(run.run_id)];
    return color ? [{ run, color }] : [];
  });

  return (
    <Screen width="wide">
      <ScreenHeader
        eyebrow="Solo administradores"
        title="Efectividad de los modelos"
        subtitle="Resultados sobre el golden dataset. El baseline A sale seleccionado como referencia; añade hasta tres ejecuciones más. Las fichas de cada experimento están en docs/EXPERIMENTOS.md."
        actions={
          <>
            {onBack ? (
              <Button variant="ghost" size="sm" onPress={onBack}>
                ← Calendario
              </Button>
            ) : null}
            <Button variant="ghost" size="sm" onPress={() => setReloadKey((key) => key + 1)}>
              Actualizar
            </Button>
          </>
        }
      >
        <AccountLine />
      </ScreenHeader>

      {error ? <Notice tone="error">{error}</Notice> : null}

      {runs?.length === 0 ? (
        <GlassCard>
          <View className="gap-2">
            <SectionTitle>Todavía no hay ejecuciones</SectionTitle>
            <Muted>Genera una por modelo desde la raíz del proyecto:</Muted>
            <CodeBlock>uv run python -m evaluation.runner generate --model qwen2.5:7b</CodeBlock>
          </View>
        </GlassCard>
      ) : null}

      <View className="flex-row flex-wrap gap-2">
        {(runs ?? []).map((run) => {
          const selected = slots.includes(run.run_id);
          return (
            <Chip
              key={run.run_id}
              label={`${run.baseline ? "Baseline A · " : ""}${run.model} · ${run.run_id} · ${run.total_cases} casos`}
              selected={selected}
              disabled={!selected && !slots.includes(null)}
              onPress={() => toggleRun(run.run_id)}
            />
          );
        })}
      </View>

      {comparison && comparison.common_cases === 0 ? (
        <Notice tone="warning">Estas ejecuciones no comparten ningún caso, así que no se pueden comparar.</Notice>
      ) : null}

      {comparison && comparison.common_cases > 0 && series.length > 0 ? (
        <View className="gap-5">
          <Legend
                series={series}
                commonCases={comparison.common_cases}
                baselineIds={new Set((runs ?? []).filter((run) => run.baseline).map((run) => run.run_id))}
              />
          <View className="flex-row flex-wrap gap-3">
            {HEADLINES.map((id) => (
              <Headline
                key={id}
                title={KPI_TITLES[id] ?? id}
                series={series}
                read={(run) => {
                  const kpi = findKpi(run, id);
                  return [percent(kpi?.value ?? null), kpi ? `${kpi.numerator}/${kpi.denominator}` : ""];
                }}
              />
            ))}
            <Headline
              title="Latencia mediana"
              series={series}
              read={(run) => [
                run.median_latency_seconds === null ? "n. d." : `${decimal(run.median_latency_seconds)} s`,
                "",
              ]}
            />
          </View>
          {LEVELS.map((level) => (
            <LevelSection key={level.id} level={level} series={series} />
          ))}
          <JudgeSection series={series} differentJudges={comparison.different_judges} />
        </View>
      ) : null}
    </Screen>
  );
}
