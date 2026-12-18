import { useEffect, useMemo, useState } from "react";
import { Pressable, Text, View } from "react-native";
import Animated from "react-native-reanimated";

import { AccountLine } from "../auth/AccountLine";
import { useAuth } from "../auth/AuthProvider";
import { Button } from "../components/Button";
import { selectableClassName } from "../components/Chip";
import { GlassCard } from "../components/GlassCard";
import { Notice, StatusText } from "../components/Notice";
import { Screen, ScreenHeader } from "../components/Screen";
import { SelectableRow } from "../components/SelectableRow";
import { Body, Muted, SectionTitle } from "../components/Typography";
import { usePressAnimation } from "../hooks/usePressAnimation";
import { cn } from "../lib/cn";
import { capitalized, dayKey, formatDay, formatTime, isPastDay, monthKey } from "../lib/dates";
import {
  fetchRoutine,
  fetchRoutines,
  type RoutineDetail,
  type RoutineSummary,
  setRoutineCompletion,
} from "../trainer/api";
import { CompletionButton } from "../trainer/CompletionButton";
import { PlanView } from "../trainer/ResultView";

const WEEKDAYS = ["L", "M", "X", "J", "V", "S", "D"];

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : "Error inesperado.";
}

/** Cells of a month grid starting on Monday: null for the padding before day 1. */
function monthCells(year: number, month: number): (Date | null)[] {
  const first = new Date(year, month, 1);
  const leading = (first.getDay() + 6) % 7;
  const days = new Date(year, month + 1, 0).getDate();
  const cells: (Date | null)[] = Array.from({ length: leading }, () => null);
  for (let day = 1; day <= days; day += 1) cells.push(new Date(year, month, day));
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}

function DayCell({
  date,
  routines,
  isToday,
  isSelected,
  onPress,
}: {
  date: Date;
  routines: RoutineSummary[];
  isToday: boolean;
  isSelected: boolean;
  onPress: () => void;
}) {
  const done = routines.length > 0 && routines.every((routine) => routine.completed_at);
  const status =
    routines.length === 0 ? "sin rutina" : done ? "rutina completada" : `${routines.length} rutina(s) pendiente(s)`;
  const press = usePressAnimation({ pressedScale: 0.92, hoverScale: 1.05 });
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${date.getDate()}, ${status}`}
      accessibilityState={{ selected: isSelected }}
      onPress={onPress}
      onPressIn={press.onPressIn}
      onPressOut={press.onPressOut}
      onHoverIn={press.onHoverIn}
      onHoverOut={press.onHoverOut}
      className="w-[14.285%] p-0.5"
    >
      <Animated.View style={press.animatedStyle}>
        <View
          className={cn(
            "h-14 items-center justify-center gap-1 rounded-2xl border",
            isSelected
              ? selectableClassName(true)
              : done
                ? "border-mint-400/40 bg-mint-400/15"
                : routines.length > 0
                  ? "border-white/15 bg-white/40 dark:bg-white/5"
                  : "border-transparent",
            isToday && !isSelected && "border-white/40",
          )}
        >
          <Text
            className={cn(
              "text-sm",
              routines.length > 0 ? "font-semibold text-slate-900 dark:text-white" : "text-slate-500 dark:text-slate-400",
            )}
          >
            {String(date.getDate())}
          </Text>
          {routines.length > 0 ? (
            done ? (
              <Text className="text-xs leading-3 text-mint-700 dark:text-mint-300">✓</Text>
            ) : (
              <View className="h-1.5 w-1.5 rounded-full bg-cyan-400" />
            )
          ) : (
            <View className="h-1.5" />
          )}
        </View>
      </Animated.View>
    </Pressable>
  );
}

function Legend() {
  return (
    <View className="flex-row flex-wrap items-center gap-x-4 gap-y-1">
      <View className="flex-row items-center gap-1.5">
        <View className="h-1.5 w-1.5 rounded-full bg-cyan-400" />
        <Muted>Rutina pendiente</Muted>
      </View>
      <View className="flex-row items-center gap-1.5">
        <Text className="text-xs leading-3 text-mint-700 dark:text-mint-300">✓</Text>
        <Muted>Completada</Muted>
      </View>
    </View>
  );
}

function formatCreated(iso: string): string {
  return new Date(iso).toLocaleString("es-ES", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

export interface CalendarScreenProps {
  apiBaseUrl: string;
  /** Opens the form to generate a routine for a day with none. The day is YYYY-MM-DD. */
  onGenerate?: (day: string) => void;
  /** Opens the form, filled in, to generate a new plan for an existing routine. */
  onModify?: (routineId: string, day: string) => void;
  /** Opens the model comparison. Shown to admins only. */
  onOpenMetrics?: () => void;
}

/**
 * Home screen after login: a month of routines, marked as pending or completed, and the
 * selected day's routine with the actions to generate or modify it.
 */
export function CalendarScreen({ apiBaseUrl, onGenerate, onModify, onOpenMetrics }: CalendarScreenProps) {
  const { isAdmin } = useAuth();
  const today = useMemo(() => new Date(), []);
  const [year, setYear] = useState(today.getFullYear());
  const [month, setMonth] = useState(today.getMonth());
  const [routines, setRoutines] = useState<RoutineSummary[]>([]);
  const [selectedDay, setSelectedDay] = useState(dayKey(today));
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<RoutineDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetchRoutines(apiBaseUrl, monthKey(year, month))
      .then((loaded) => {
        if (!active) return;
        setError(null);
        setRoutines(loaded);
      })
      .catch((reason: unknown) => {
        if (active) setError(messageOf(reason));
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl, year, month]);

  const byDay = useMemo(() => {
    const groups = new Map<string, RoutineSummary[]>();
    for (const routine of routines) groups.set(routine.day, [...(groups.get(routine.day) ?? []), routine]);
    return groups;
  }, [routines]);
  const dayRoutines = byDay.get(selectedDay) ?? [];

  // Open the newest routine of the selected day; the list lets you pick another one.
  useEffect(() => {
    const ids = dayRoutines.map((routine) => routine.id);
    if (!selectedId || !ids.includes(selectedId)) setSelectedId(ids.at(-1) ?? null);
  }, [dayRoutines, selectedId]);

  useEffect(() => {
    let active = true;
    setDetail(null);
    if (!selectedId) return;
    fetchRoutine(apiBaseUrl, selectedId)
      .then((loaded) => {
        if (active) setDetail(loaded);
      })
      .catch((reason: unknown) => {
        if (active) setError(messageOf(reason));
      });
    return () => {
      active = false;
    };
  }, [apiBaseUrl, selectedId]);

  function moveMonth(step: number) {
    const target = new Date(year, month + step, 1);
    setYear(target.getFullYear());
    setMonth(target.getMonth());
  }

  async function setCompleted(id: string, completed: boolean): Promise<string | null> {
    const updated = await setRoutineCompletion(apiBaseUrl, id, completed);
    setRoutines((current) =>
      current.map((routine) => (routine.id === id ? { ...routine, completed_at: updated.completed_at } : routine)),
    );
    return updated.completed_at;
  }

  const title = capitalized(
    new Date(year, month, 1).toLocaleDateString("es-ES", { month: "long", year: "numeric" }),
  );

  return (
    <Screen>
      <ScreenHeader
        eyebrow="Entrenador IA"
        title="Tu calendario"
        subtitle="Elige un día para ver su rutina, generar una nueva o modificarla."
        actions={
          onOpenMetrics && isAdmin ? (
            <Button variant="ghost" size="sm" onPress={onOpenMetrics}>
              Comparar modelos →
            </Button>
          ) : null
        }
      >
        <AccountLine />
      </ScreenHeader>

      {error ? <Notice tone="error">{error}</Notice> : null}

      <GlassCard>
        <View className="gap-3">
          <View className="flex-row items-center justify-between">
            <Button variant="ghost" size="sm" onPress={() => moveMonth(-1)} accessibilityLabel="Mes anterior">
              ←
            </Button>
            <SectionTitle>{title}</SectionTitle>
            <Button variant="ghost" size="sm" onPress={() => moveMonth(1)} accessibilityLabel="Mes siguiente">
              →
            </Button>
          </View>
          <View className="flex-row">
            {WEEKDAYS.map((weekday) => (
              <Text key={weekday} className="w-[14.285%] text-center text-xs text-slate-500 dark:text-slate-400">
                {weekday}
              </Text>
            ))}
          </View>
          <View className="flex-row flex-wrap">
            {monthCells(year, month).map((date, index) =>
              date ? (
                <DayCell
                  key={dayKey(date)}
                  date={date}
                  routines={byDay.get(dayKey(date)) ?? []}
                  isToday={dayKey(date) === dayKey(today)}
                  isSelected={dayKey(date) === selectedDay}
                  onPress={() => setSelectedDay(dayKey(date))}
                />
              ) : (
                <View key={`empty-${index}`} className="w-[14.285%]" />
              ),
            )}
          </View>
          <Legend />
        </View>
      </GlassCard>

      <GlassCard intensity="heavy">
        <View className="gap-4">
          <View className="flex-row flex-wrap items-center justify-between gap-3">
            <SectionTitle>{formatDay(selectedDay)}</SectionTitle>
            {detail && onModify ? (
              <Button variant="glass" size="sm" onPress={() => onModify(detail.id, selectedDay)}>
                Modificar rutina
              </Button>
            ) : null}
          </View>

          {dayRoutines.length === 0 ? (
            isPastDay(selectedDay, dayKey(today)) ? (
              <Body>No generaste ninguna rutina este día.</Body>
            ) : (
              <View className="gap-3">
                <Body>Todavía no tienes rutina para este día.</Body>
                {onGenerate ? (
                  <Button size="lg" fullWidth onPress={() => onGenerate(selectedDay)}>
                    Generar nueva rutina
                  </Button>
                ) : null}
              </View>
            )
          ) : null}

          {dayRoutines.length > 1 ? (
            <View className="gap-2">
              {dayRoutines.map((routine) => (
                <SelectableRow
                  key={routine.id}
                  selected={routine.id === selectedId}
                  onPress={() => setSelectedId(routine.id)}
                  className="flex-row items-center justify-between gap-2"
                >
                  <Text className="flex-1 text-sm text-slate-900 dark:text-white">
                    {`${formatTime(routine.created_at)} · ${routine.title}`}
                  </Text>
                  {routine.completed_at ? (
                    <StatusText tone="success" size="xs">
                      Completada
                    </StatusText>
                  ) : (
                    <Muted>Pendiente</Muted>
                  )}
                </SelectableRow>
              ))}
            </View>
          ) : null}

          {detail ? (
            <View className="gap-4">
              <Muted>{`Generada el ${formatCreated(detail.created_at)} · «${detail.session_request}»`}</Muted>
              <PlanView plan={detail.plan} />
              <CompletionButton
                key={detail.id}
                completedAt={detail.completed_at}
                onChange={(completed) => setCompleted(detail.id, completed)}
              />
            </View>
          ) : null}
        </View>
      </GlassCard>
    </Screen>
  );
}
