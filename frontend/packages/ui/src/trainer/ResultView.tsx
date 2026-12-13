import { useState } from "react";
import { Platform, Text, View } from "react-native";

import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { GlassCard } from "../components/GlassCard";
import { cn } from "../lib/cn";
import type { Exercise, JudgeResult, PlanCheck, SessionResult, TrainingPlan } from "./api";
import { CompletionButton } from "./CompletionButton";
import { JudgePanel } from "./JudgePanel";
import { label } from "./labels";

const MONO = Platform.select({ web: "ui-monospace, Menlo, monospace", ios: "Menlo", default: "monospace" });

function Heading({ children }: { children: string }) {
  return <Text className="text-xs font-semibold uppercase tracking-widest text-cyan-700 dark:text-cyan-300">{children}</Text>;
}

function Body({ children, className }: { children: string; className?: string }) {
  return <Text className={cn("text-sm leading-5 text-slate-700 dark:text-slate-200", className)}>{children}</Text>;
}

function BulletList({ items }: { items: string[] }) {
  return (
    <View className="gap-1">
      {items.map((item, index) => (
        <Body key={`${index}-${item}`}>{`•  ${item}`}</Body>
      ))}
    </View>
  );
}

function repRange(exercise: Exercise): string | null {
  const { reps_min: low, reps_max: high } = exercise;
  if (low == null || high == null) return null;
  return low === high ? `${low}` : `${low}–${high}`;
}

function prescription(exercise: Exercise): string {
  const parts: string[] = [];
  const reps = repRange(exercise);
  if (exercise.sets != null && reps != null) parts.push(`${exercise.sets} × ${reps}`);
  else if (reps != null) parts.push(`${reps} reps`);
  if (exercise.duration_minutes != null) parts.push(`${exercise.duration_minutes} min`);
  if (exercise.rest_seconds != null) parts.push(`descanso ${exercise.rest_seconds} s`);
  if (exercise.rpe != null) parts.push(`RPE ${exercise.rpe}`);
  return parts.join(" · ");
}

function muscles(exercise: Exercise): string {
  const primary = exercise.primary_muscle_group ? [label(exercise.primary_muscle_group)] : [];
  const secondary = (exercise.secondary_muscle_groups ?? []).map(label);
  if (primary.length === 0 && secondary.length === 0) return "";
  return secondary.length > 0 ? `${primary.join("")} · también ${secondary.join(", ")}` : primary.join("");
}

function blockSummary(exercises: Exercise[]): string {
  const sets = exercises.reduce((total, exercise) => total + (exercise.sets ?? 0), 0);
  const groups = [...new Set(exercises.map((e) => e.primary_muscle_group).filter((g): g is string => !!g))];
  const parts = [`${exercises.length} ${exercises.length === 1 ? "ejercicio" : "ejercicios"}`];
  if (sets > 0) parts.push(`${sets} series`);
  if (groups.length > 0) parts.push(groups.map(label).join(", "));
  return parts.join(" · ");
}

function ExerciseRow({ exercise, index }: { exercise: Exercise; index: number }) {
  return (
    <View className="gap-1.5 rounded-2xl border border-white/10 bg-white/40 p-3 dark:bg-white/5">
      <View className="flex-row items-center justify-between gap-2">
        <Text className="flex-1 text-base font-semibold text-slate-900 dark:text-white">
          {`${index + 1}. ${exercise.name}`}
        </Text>
        <Text className="text-xs text-slate-500 dark:text-slate-400">{label(exercise.priority)}</Text>
      </View>
      <Text className="text-sm font-medium text-mint-700 dark:text-mint-300">{prescription(exercise)}</Text>
      {muscles(exercise) ? (
        <Text className="text-xs text-slate-500 dark:text-slate-400">{muscles(exercise)}</Text>
      ) : null}
      <BulletList items={exercise.instructions} />
    </View>
  );
}

export function PlanView({ plan }: { plan: TrainingPlan }) {
  const warmUp = [
    ...(plan.warm_up?.general_activation ?? []),
    ...(plan.warm_up?.specific_warmup ?? []),
    ...(plan.warm_up?.warmup_sets ?? []),
  ];
  return (
    <View className="gap-4">
      <View className="gap-2">
        <Text className="text-2xl font-semibold text-slate-900 dark:text-white">{plan.title}</Text>
        <View className="flex-row flex-wrap gap-2">
          <Badge variant="info">{label(plan.main_focus)}</Badge>
          <Badge variant="success">{`${plan.estimated_duration_minutes} min`}</Badge>
        </View>
      </View>

      {warmUp.length > 0 ? (
        <View className="gap-2">
          <Heading>Calentamiento</Heading>
          <BulletList items={warmUp} />
        </View>
      ) : null}

      <View className="gap-2">
        <Heading>Ejercicios propuestos</Heading>
        <Body className="text-slate-500 dark:text-slate-400">{blockSummary(plan.main_block)}</Body>
        {plan.main_block.map((exercise, index) => (
          <ExerciseRow key={`${index}-${exercise.name}`} exercise={exercise} index={index} />
        ))}
      </View>

      {plan.additional_cardio ? (
        <View className="gap-2">
          <Heading>Cardio adicional</Heading>
          <Body>
            {`${plan.additional_cardio.activity_type} · ${plan.additional_cardio.duration_minutes} min · intensidad ${label(plan.additional_cardio.intensity).toLowerCase()}`}
          </Body>
          {plan.additional_cardio.instructions ? <Body>{plan.additional_cardio.instructions}</Body> : null}
        </View>
      ) : null}

      {plan.cool_down ? (
        <View className="gap-2">
          <Heading>Vuelta a la calma</Heading>
          <BulletList items={plan.cool_down.exercises} />
          {plan.cool_down.instructions ? <Body>{plan.cool_down.instructions}</Body> : null}
        </View>
      ) : null}

      {plan.general_notes ? (
        <View className="gap-2">
          <Heading>Notas</Heading>
          <Body>{plan.general_notes}</Body>
        </View>
      ) : null}
    </View>
  );
}

function Notice({ tone, title, children }: { tone: "warning" | "info"; title: string; children: string }) {
  return (
    <View
      className={cn(
        "gap-1 rounded-2xl border p-3",
        tone === "warning" ? "border-amber-400/50 bg-amber-400/10" : "border-cyan-300/40 bg-cyan-400/10",
      )}
    >
      <Text className="text-sm font-semibold text-slate-900 dark:text-white">{title}</Text>
      <Body>{children}</Body>
    </View>
  );
}

const CHECK_TITLES: Record<PlanCheck["check"], string> = {
  volume: "Volumen de series razonable",
  uniqueness: "Sin ejercicios repetidos",
  available_time: "Cabe en el tiempo disponible",
  level: "Adecuado al nivel",
  injury: "Compatible con las zonas afectadas",
};

function PlanChecks({ checks }: { checks: PlanCheck[] }) {
  return (
    <View className="gap-2">
      <Heading>Comprobaciones automáticas</Heading>
      {checks.map((item) => (
        <View key={item.check} className="gap-0.5">
          <Text
            className={cn(
              "text-sm font-medium",
              item.passed ? "text-mint-700 dark:text-mint-300" : "text-amber-700 dark:text-amber-300",
            )}
          >
            {`${item.passed ? "✓" : "⚠"}  ${CHECK_TITLES[item.check]}`}
          </Text>
          {!item.passed && item.details.length > 0 ? (
            <Body className="pl-5 text-xs">{item.details.join("\n")}</Body>
          ) : null}
        </View>
      ))}
    </View>
  );
}

export interface ResultViewProps {
  result: SessionResult;
  /** Scores the plan with the judge. Omit it to hide the judge panel. */
  onJudge?: (plan: TrainingPlan) => Promise<JudgeResult>;
  judgeModel?: string | null;
  /** Marks the saved routine as done or not done. Omit it to hide the button. */
  onSetCompleted?: (completed: boolean) => Promise<string | null>;
}

export function ResultView({ result, onJudge, judgeModel = null, onSetCompleted }: ResultViewProps) {
  const [showRaw, setShowRaw] = useState(!result.is_valid);
  const { response, time_coherence: coherence } = result;

  return (
    <GlassCard intensity="heavy" glow={result.is_valid}>
      <View className="gap-4">
        {response?.response_type === "plan" ? <PlanView plan={response.plan} /> : null}

        {response?.response_type === "plan" && onSetCompleted ? (
          <CompletionButton completedAt={null} onChange={onSetCompleted} />
        ) : null}

        {result.plan_checks.length > 0 ? <PlanChecks checks={result.plan_checks} /> : null}

        {response?.response_type === "plan" && onJudge ? (
          <JudgePanel judgeModel={judgeModel} onJudge={() => onJudge(response.plan)} />
        ) : null}

        {response?.response_type === "clarification" ? (
          <View className="gap-2">
            <Heading>Necesito un poco más de información</Heading>
            <BulletList items={response.questions} />
          </View>
        ) : null}

        {response?.response_type === "safety_referral" ? (
          <Notice tone="warning" title="No es seguro generar esta sesión">
            {response.message}
          </Notice>
        ) : null}

        {response?.response_type === "out_of_scope" ? (
          <Notice tone="info" title="Fuera del alcance actual">
            {response.message}
          </Notice>
        ) : null}

        {!result.is_valid ? (
          <Notice tone="warning" title="La respuesta del modelo no cumple el esquema">
            {result.validation_errors.map((error) => `${error.location}: ${error.message}`).join("\n")}
          </Notice>
        ) : null}

        {result.scope_violations.length > 0 ? (
          <Notice tone="warning" title="Fuera del alcance activo">
            {result.scope_violations.join("\n")}
          </Notice>
        ) : null}

        {coherence && !coherence.within_tolerance ? (
          <Notice tone="info" title="La duración declarada no cuadra">
            {`El plan declara ${coherence.declared_minutes} min, pero la estimación da ${Math.round(coherence.calculated_minutes)} min.`}
          </Notice>
        ) : null}

        <View className="flex-row flex-wrap items-center justify-between gap-2">
          <Text className="text-xs text-slate-500 dark:text-slate-400">
            {`${result.metadata.model} · ${result.metadata.latency_seconds.toFixed(1)} s`}
          </Text>
          <Button variant="ghost" size="sm" onPress={() => setShowRaw((value) => !value)}>
            {showRaw ? "Ocultar JSON" : "Ver JSON del modelo"}
          </Button>
        </View>

        {showRaw ? (
          <View className="rounded-2xl bg-abyss-950/70 p-3">
            <Text selectable style={{ fontFamily: MONO }} className="text-xs leading-4 text-slate-200">
              {result.raw_output || "(respuesta vacía)"}
            </Text>
          </View>
        ) : null}
      </View>
    </GlassCard>
  );
}
