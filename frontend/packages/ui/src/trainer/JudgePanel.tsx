import { useState } from "react";
import { Text, View } from "react-native";

import { Button } from "../components/Button";
import { Notice } from "../components/Notice";
import { Body, Eyebrow, Inset, Label, Muted } from "../components/Typography";
import { cn } from "../lib/cn";
import type { JudgeCriterion, JudgeResult } from "./api";

const CRITERIA: { id: JudgeCriterion; title: string }[] = [
  { id: "profile_alignment", title: "Ajuste al perfil" },
  { id: "request_adherence", title: "Fidelidad a la petición" },
  { id: "programming_quality", title: "Calidad de la programación" },
  { id: "safety_and_compatibility", title: "Seguridad y compatibilidad" },
];

/** A score of 2 or less means "poor" or worse in the judge rubric. */
const LOW_SCORE = 2;

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Error inesperado.";
}

function ScoreRow({ title, score, reasoning }: { title: string; score: number; reasoning: string }) {
  const low = score <= LOW_SCORE;
  return (
    <View className="gap-1.5" accessible accessibilityLabel={`${title}: ${score} de 5. ${reasoning}`}>
      <View className="flex-row items-center gap-3">
        <Label className="flex-1">{title}</Label>
        <Text
          className={cn(
            "text-sm font-semibold",
            low ? "text-amber-700 dark:text-amber-300" : "text-slate-900 dark:text-white",
          )}
        >
          {`${low ? "⚠  " : ""}${score}/5`}
        </Text>
      </View>
      <View className="h-2 overflow-hidden rounded bg-white/10">
        <View
          style={{ width: `${(score / 5) * 100}%` }}
          className={cn("h-2 rounded-r", low ? "bg-amber-400" : "bg-cyan-400")}
        />
      </View>
      <Muted>{reasoning}</Muted>
    </View>
  );
}

export interface JudgePanelProps {
  judgeModel: string | null;
  onJudge: () => Promise<JudgeResult>;
}

/** Second opinion on a valid plan. It never changes the plan or its validation. */
export function JudgePanel({ judgeModel, onJudge }: JudgePanelProps) {
  const [result, setResult] = useState<JudgeResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isJudging, setIsJudging] = useState(false);

  async function judge() {
    setIsJudging(true);
    setError(null);
    try {
      setResult(await onJudge());
    } catch (reason) {
      setError(messageOf(reason));
    } finally {
      setIsJudging(false);
    }
  }

  const judgment = result?.judgment;
  const model = result?.metadata.model ?? judgeModel ?? "juez";
  const seconds = result?.metadata.latency_ms != null ? ` · ${(result.metadata.latency_ms / 1000).toFixed(1)} s` : "";

  return (
    <Inset className="gap-3">
      <View className="gap-1">
        <Eyebrow>Evaluación del juez</Eyebrow>
        <Muted>
          {`Otro modelo (${model}) puntúa el plan de 0 a 5. Es una segunda opinión automática, no una revisión experta.`}
        </Muted>
      </View>

      {!result || error ? (
        <Button variant="glass" size="sm" isLoading={isJudging} onPress={() => void judge()}>
          {isJudging ? "Evaluando…" : error ? "Reintentar" : "Evaluar con el juez"}
        </Button>
      ) : null}
      {isJudging ? <Muted className="text-center">El juez local puede tardar uno o dos minutos.</Muted> : null}
      {error ? <Notice tone="error">{error}</Notice> : null}

      {result && !judgment ? (
        <Notice tone="warning" title="La respuesta del juez no cumple su esquema, así que no hay puntuación">
          {result.validation_errors.map((item) => `${item.location}: ${item.message}`).join("\n")}
        </Notice>
      ) : null}

      {judgment ? (
        <View className="gap-4">
          {judgment.critical_flags.length > 0 ? (
            <Notice tone="warning" title="Problemas graves">
              {judgment.critical_flags.map((flag) => `•  ${flag}`).join("\n")}
            </Notice>
          ) : null}
          {CRITERIA.map(({ id, title }) => (
            <ScoreRow key={id} title={title} score={judgment[id].score} reasoning={judgment[id].reasoning} />
          ))}
          <Body>{judgment.overall_summary}</Body>
          <Muted>{`${model}${seconds} · El juez responde en inglés.`}</Muted>
        </View>
      ) : null}
    </Inset>
  );
}
