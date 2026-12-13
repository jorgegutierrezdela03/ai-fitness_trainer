import { useEffect, useMemo, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";

import { Button } from "../components/Button";
import { GlassCard } from "../components/GlassCard";
import { GradientBackground } from "../demo/GradientBackground";
import { GlassBackdrop, GlassProvider } from "../glass/GlassProvider";
import { cn } from "../lib/cn";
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

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

/** Local YYYY-MM-DD, the same format the server uses for `day`. */
function dayKey(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function monthKey(year: number, month: number): string {
  return `${year}-${pad(month + 1)}`;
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

function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function formatDay(key: string): string {
  const [year = 0, month = 1, day = 1] = key.split("-").map(Number);
  return capitalized(
    new Date(year, month - 1, day).toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" }),
  );
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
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
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${date.getDate()}, ${status}`}
      accessibilityState={{ selected: isSelected }}
      onPress={onPress}
      className="w-[14.285%] p-0.5"
    >
      <View
        className={cn(
          "h-14 items-center justify-center gap-1 rounded-xl border",
          isSelected ? "border-cyan-300/70 bg-cyan-400/20" : "border-transparent",
          isToday && !isSelected && "border-white/30",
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
    </Pressable>
  );
}

export interface CalendarScreenProps {
  apiBaseUrl: string;
  onBack?: () => void;
}

/** Month view of the generated routines, with each day's routine and its completion. */
export function CalendarScreen({ apiBaseUrl, onBack }: CalendarScreenProps) {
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
    <GlassProvider>
      <View className="flex-1 overflow-hidden bg-abyss-950 web:min-h-screen">
        <GlassBackdrop>
          <GradientBackground animated={false} />
        </GlassBackdrop>
        <ScrollView className="flex-1" contentContainerClassName="mx-auto w-full max-w-2xl gap-5 px-5 pb-20 pt-16">
          <View className="gap-2">
            <Text className="text-3xl font-bold tracking-tight text-slate-900 dark:text-white">Tu calendario</Text>
            <Text className="text-base text-slate-600 dark:text-slate-300">
              Los días con punto tienen una rutina pendiente; con ✓, completada.
            </Text>
            {onBack ? (
              <View className="flex-row">
                <Button variant="ghost" size="sm" onPress={onBack}>
                  ← Generar sesión
                </Button>
              </View>
            ) : null}
          </View>

          {error ? (
            <GlassCard>
              <Text className="text-sm text-rose-600 dark:text-rose-300">{error}</Text>
            </GlassCard>
          ) : null}

          <GlassCard>
            <View className="gap-3">
              <View className="flex-row items-center justify-between">
                <Button variant="ghost" size="sm" onPress={() => moveMonth(-1)} accessibilityLabel="Mes anterior">
                  ←
                </Button>
                <Text className="text-lg font-semibold text-slate-900 dark:text-white">{title}</Text>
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
            </View>
          </GlassCard>

          <GlassCard intensity="heavy">
            <View className="gap-4">
              <Text className="text-sm font-semibold text-slate-600 dark:text-slate-300">
                {formatDay(selectedDay)}
              </Text>

              {dayRoutines.length === 0 ? (
                <Text className="text-sm text-slate-600 dark:text-slate-300">No generaste ninguna rutina este día.</Text>
              ) : null}

              {dayRoutines.length > 1 ? (
                <View className="gap-2">
                  {dayRoutines.map((routine) => (
                    <Pressable
                      key={routine.id}
                      accessibilityRole="button"
                      onPress={() => setSelectedId(routine.id)}
                      className={cn(
                        "flex-row items-center justify-between gap-2 rounded-xl border px-3 py-2",
                        routine.id === selectedId ? "border-cyan-300/70 bg-cyan-400/20" : "border-white/10",
                      )}
                    >
                      <Text className="flex-1 text-sm text-slate-900 dark:text-white">
                        {`${formatTime(routine.created_at)} · ${routine.title}`}
                      </Text>
                      <Text className="text-xs text-slate-600 dark:text-slate-300">
                        {routine.completed_at ? "✓ Completada" : "Pendiente"}
                      </Text>
                    </Pressable>
                  ))}
                </View>
              ) : null}

              {detail ? (
                <View className="gap-4">
                  <Text className="text-xs text-slate-600 dark:text-slate-300">
                    {`Generada a las ${formatTime(detail.created_at)} · «${detail.session_request}»`}
                  </Text>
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
        </ScrollView>
      </View>
    </GlassProvider>
  );
}
