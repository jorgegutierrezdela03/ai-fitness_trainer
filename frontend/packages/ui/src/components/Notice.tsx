import type { ReactNode } from "react";
import { Text, View } from "react-native";

import { cn } from "../lib/cn";
import { Body } from "./Typography";

export type Tone = "error" | "warning" | "info" | "success";

const TEXT: Record<Tone, string> = {
  error: "text-rose-600 dark:text-rose-300",
  warning: "text-amber-700 dark:text-amber-300",
  info: "text-cyan-700 dark:text-cyan-200",
  success: "text-mint-700 dark:text-mint-300",
};

const BOX: Record<Tone, string> = {
  error: "border-rose-400/50 bg-rose-400/10",
  warning: "border-amber-400/50 bg-amber-400/10",
  info: "border-cyan-300/40 bg-cyan-400/10",
  success: "border-mint-400/40 bg-mint-400/10",
};

const ICON: Record<Tone, string> = { error: "✕", warning: "⚠", info: "ℹ", success: "✓" };

export interface StatusTextProps {
  tone: Tone;
  children: string;
  size?: "xs" | "sm";
  className?: string;
}

/** One line of status in the tone colour, with its icon. */
export function StatusText({ tone, children, size = "sm", className }: StatusTextProps) {
  return (
    <Text
      accessibilityLiveRegion={tone === "error" ? "polite" : undefined}
      className={cn(size === "xs" ? "text-xs" : "text-sm font-medium", TEXT[tone], className)}
    >
      {`${ICON[tone]}  ${children}`}
    </Text>
  );
}

export interface NoticeProps {
  tone: Tone;
  title?: string;
  /** Text, or extra content such as a retry button. */
  children?: ReactNode;
  className?: string;
}

/** Boxed message for errors, warnings and explanations. */
export function Notice({ tone, title, children, className }: NoticeProps) {
  return (
    <View
      accessibilityRole={tone === "error" ? "alert" : undefined}
      className={cn("gap-2 rounded-2xl border p-3", BOX[tone], className)}
    >
      {title ? <StatusText tone={tone}>{title}</StatusText> : null}
      {typeof children === "string" ? (
        title ? (
          <Body>{children}</Body>
        ) : (
          <StatusText tone={tone}>{children}</StatusText>
        )
      ) : (
        children
      )}
    </View>
  );
}
