import { useState } from "react";
import { Text, View } from "react-native";

import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { GlassCard } from "../components/GlassCard";
import { Notice, StatusText } from "../components/Notice";
import { Body, BulletList, CodeBlock, Eyebrow, Inset, Muted } from "../components/Typography";
import type { Exercise, JudgeResult, PlanCheck, SessionResult, TrainingPlan } from "./api";
import { CompletionButton } from "./CompletionButton";
import { JudgePanel } from "./JudgePanel";
import { label } from "./labels";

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
  if (exercise.cardio_intensity) parts.push(`intensidad ${label(exercise.cardio_intensity).toLowerCase()}`);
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
  const cardioMinutes = exercises
    .filter((exercise) => exercise.modality === "Cardio")
    .reduce((total, exercise) => total + (exercise.duration_minutes ?? 0), 0);
  const parts = [`${exercises.length} ${exercises.length === 1 ? "ejercicio" : "ejercicios"}`];
  if (sets > 0) parts.push(`${sets} series`);
  if (cardioMinutes > 0) parts.push(`${cardioMinutes} min de cardio`);
  if (groups.length > 0) parts.push(groups.map(label).join(", "));
  return parts.join(" · ");
}

function ExerciseRow({ exercise, index }: { exercise: Exercise; index: number }) {
  return (
    <Inset>
      <View className="flex-row items-center justify-between gap-2">
        <Text className="flex-1 text-base font-semibold text-slate-900 dark:text-white">
          {`${index + 1}. ${exercise.name}`}
        </Text>
        <View className="flex-row items-center gap-2">
          {exercise.modality !== "Strength" ? (
            <Badge variant="info">{label(exercise.modality)}</Badge>
          ) : null}
          <Muted>{label(exercise.priority)}</Muted>
        </View>
      </View>
      <Text className="text-sm font-medium text-mint-700 dark:text-mint-300">{prescription(exercise)}</Text>
      {muscles(exercise) ? (
        <Muted>{muscles(exercise)}</Muted>
      ) : null}
      <BulletList items={exercise.instructions} />
    </Inset>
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
          <Eyebrow>Calentamiento</Eyebrow>
          <BulletList items={warmUp} />
        </View>
      ) : null}

      <View className="gap-2">
        <Eyebrow>Ejercicios propuestos</Eyebrow>
        <Muted>{blockSummary(plan.main_block)}</Muted>
        {plan.main_block.map((exercise, index) => (
          <ExerciseRow key={`${index}-${exercise.name}`} exercise={exercise} index={index} />
        ))}
      </View>

      {plan.additional_cardio ? (
        <View className="gap-2">
          <Eyebrow>Cardio final</Eyebrow>
          <Body>
            {`${plan.additional_cardio.activity_type} · ${plan.additional_cardio.duration_minutes} min · intensidad ${label(plan.additional_cardio.intensity).toLowerCase()}`}
          </Body>
          {plan.additional_cardio.instructions ? <Body>{plan.additional_cardio.instructions}</Body> : null}
        </View>
      ) : null}

      {plan.cool_down ? (
        <View className="gap-2">
          <Eyebrow>Vuelta a la calma</Eyebrow>
          <BulletList items={plan.cool_down.exercises} />
          {plan.cool_down.instructions ? <Body>{plan.cool_down.instructions}</Body> : null}
        </View>
      ) : null}

      {plan.general_notes ? (
        <View className="gap-2">
          <Eyebrow>Notas</Eyebrow>
          <Body>{plan.general_notes}</Body>
        </View>
      ) : null}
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
      <Eyebrow>Comprobaciones automáticas</Eyebrow>
      {checks.map((item) => (
        <View key={item.check} className="gap-0.5">
          <StatusText tone={item.passed ? "success" : "warning"}>{CHECK_TITLES[item.check]}</StatusText>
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
            <Eyebrow>Necesito un poco más de información</Eyebrow>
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
          <Muted>{`${result.metadata.model} · ${result.metadata.latency_seconds.toFixed(1)} s`}</Muted>
          <Button variant="ghost" size="sm" onPress={() => setShowRaw((value) => !value)}>
            {showRaw ? "Ocultar JSON" : "Ver JSON del modelo"}
          </Button>
        </View>

        {showRaw ? (
          <CodeBlock>{result.raw_output || "(respuesta vacía)"}</CodeBlock>
        ) : null}
      </View>
    </GlassCard>
  );
}
