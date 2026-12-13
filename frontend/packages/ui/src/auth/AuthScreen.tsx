import { useState } from "react";
import { ScrollView, Text, View } from "react-native";

import { Button } from "../components/Button";
import { Chip } from "../components/Chip";
import { GlassCard } from "../components/GlassCard";
import { Input } from "../components/Input";
import { GradientBackground } from "../demo/GradientBackground";
import { GlassBackdrop, GlassProvider } from "../glass/GlassProvider";
import { useAuth } from "./AuthProvider";

const MIN_PASSWORD = 8;

export function AuthScreen() {
  const { login, register } = useAuth();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);

  const tooShort = mode === "register" && password.length > 0 && password.length < MIN_PASSWORD;

  async function submit() {
    setIsSending(true);
    setError(null);
    try {
      await (mode === "login" ? login : register)(email.trim(), password);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Error inesperado.");
    } finally {
      setIsSending(false);
    }
  }

  return (
    <GlassProvider>
      <View className="flex-1 overflow-hidden bg-abyss-950 web:min-h-screen">
        <GlassBackdrop>
          <GradientBackground animated={false} />
        </GlassBackdrop>
        <ScrollView
          className="flex-1"
          keyboardShouldPersistTaps="handled"
          contentContainerClassName="mx-auto w-full max-w-md gap-5 px-5 pb-20 pt-24"
        >
          <View className="gap-2">
            <Text className="text-3xl font-bold tracking-tight text-slate-900 dark:text-white">FitEvidence AI</Text>
            <Text className="text-base text-slate-600 dark:text-slate-300">
              {mode === "login" ? "Inicia sesión para generar y ver tus rutinas." : "Crea tu cuenta."}
            </Text>
          </View>
          <GlassCard>
            <View className="gap-4">
              <View className="flex-row gap-2">
                <Chip label="Iniciar sesión" selected={mode === "login"} onPress={() => setMode("login")} />
                <Chip label="Crear cuenta" selected={mode === "register"} onPress={() => setMode("register")} />
              </View>
              <Input
                label="Email"
                autoCapitalize="none"
                autoComplete="email"
                keyboardType="email-address"
                value={email}
                onChangeText={setEmail}
              />
              <Input
                label="Contraseña"
                secureTextEntry
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                value={password}
                onChangeText={setPassword}
                onSubmitEditing={() => void submit()}
                error={tooShort ? `Al menos ${MIN_PASSWORD} caracteres.` : undefined}
              />
              <Button
                size="lg"
                fullWidth
                isLoading={isSending}
                disabled={!email.trim() || !password || tooShort}
                onPress={() => void submit()}
              >
                {mode === "login" ? "Entrar" : "Registrarme"}
              </Button>
              {error ? <Text className="text-sm text-rose-600 dark:text-rose-300">{error}</Text> : null}
            </View>
          </GlassCard>
        </ScrollView>
      </View>
    </GlassProvider>
  );
}
