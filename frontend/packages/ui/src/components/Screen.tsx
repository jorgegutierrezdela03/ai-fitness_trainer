import { cva, type VariantProps } from "class-variance-authority";
import type { ReactNode } from "react";
import { ActivityIndicator, ScrollView, Text, View } from "react-native";

import { GradientBackground } from "../demo/GradientBackground";
import { GlassBackdrop, GlassProvider } from "../glass/GlassProvider";
import { cn } from "../lib/cn";
import { palette } from "../theme/tokens";
import { Badge } from "./Badge";

export const screenContentVariants = cva("mx-auto w-full gap-5 px-5 pb-20 pt-16", {
  variants: {
    width: {
      narrow: "max-w-md",
      default: "max-w-2xl",
      wide: "max-w-4xl",
    },
  },
  defaultVariants: { width: "default" },
});

export interface ScreenProps extends VariantProps<typeof screenContentVariants> {
  children: ReactNode;
  /** Slow drift of the backdrop. Off by default: it costs a blur recalculation per frame. */
  animated?: boolean;
  /** Centres the content vertically instead of scrolling, for loading and empty states. */
  centered?: boolean;
}

/**
 * Shared frame of every screen: dark base, gradient backdrop and a centred column.
 * The backdrop is a sibling of the glass, never its parent.
 */
export function Screen({ children, width, animated = false, centered = false }: ScreenProps) {
  return (
    <GlassProvider>
      <View className="flex-1 overflow-hidden bg-abyss-950 web:min-h-screen">
        <GlassBackdrop>
          <GradientBackground animated={animated} />
        </GlassBackdrop>
        {centered ? (
          <View className={cn(screenContentVariants({ width }), "flex-1 items-center justify-center py-16")}>
            {children}
          </View>
        ) : (
          <ScrollView
            className="flex-1"
            keyboardShouldPersistTaps="handled"
            contentContainerClassName={screenContentVariants({ width })}
          >
            {children}
          </ScrollView>
        )}
      </View>
    </GlassProvider>
  );
}

export interface ScreenHeaderProps {
  title: string;
  subtitle?: string;
  /** Short context shown above the title as a glowing badge. */
  eyebrow?: string;
  /** Navigation and secondary actions, usually ghost buttons. */
  actions?: ReactNode;
  children?: ReactNode;
}

/** Title block at the top of a screen. Every screen uses it, so they all start the same way. */
export function ScreenHeader({ title, subtitle, eyebrow, actions, children }: ScreenHeaderProps) {
  return (
    <View className="gap-2">
      {eyebrow ? <Badge variant="glow">{eyebrow}</Badge> : null}
      <Text accessibilityRole="header" className="text-3xl font-bold tracking-tight text-slate-900 dark:text-white">
        {title}
      </Text>
      {subtitle ? <Text className="text-base text-slate-600 dark:text-slate-300">{subtitle}</Text> : null}
      {children}
      {actions ? <View className="-ml-1 flex-row flex-wrap items-center gap-1">{actions}</View> : null}
    </View>
  );
}

/** Full screen spinner on the same backdrop as the rest of the app. */
export function LoadingScreen() {
  return (
    <Screen centered>
      <ActivityIndicator color={palette.cyan["300"]} />
    </Screen>
  );
}
