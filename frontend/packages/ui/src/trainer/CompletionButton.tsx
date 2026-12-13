import { useState } from "react";
import { Text, View } from "react-native";

import { Button } from "../components/Button";

export interface CompletionButtonProps {
  completedAt: string | null;
  /** Saves the new state and returns the stored completion time, or null when undone. */
  onChange: (completed: boolean) => Promise<string | null>;
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString("es-ES", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
}

/** Marks a routine as done. The state comes from the server, so it survives a reload. */
export function CompletionButton({ completedAt, onChange }: CompletionButtonProps) {
  const [current, setCurrent] = useState(completedAt);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    setIsSaving(true);
    setError(null);
    try {
      setCurrent(await onChange(current === null));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "No se ha podido guardar.");
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <View className="gap-2">
      {current ? (
        <Text className="text-sm font-semibold text-mint-700 dark:text-mint-300">
          {`✓ Completada el ${formatTime(current)}`}
        </Text>
      ) : null}
      <Button
        variant={current ? "ghost" : "primary"}
        size={current ? "sm" : "md"}
        fullWidth={!current}
        isLoading={isSaving}
        onPress={() => void toggle()}
      >
        {current ? "Desmarcar como completada" : "Marcar como completada"}
      </Button>
      {error ? <Text className="text-sm text-rose-600 dark:text-rose-300">{error}</Text> : null}
    </View>
  );
}
