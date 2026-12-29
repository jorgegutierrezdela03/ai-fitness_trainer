# FitEvidence Frontend

Monorepo con una librería de componentes de cristal para Web, iOS y Android.

| Paquete | Contenido |
|---|---|
| `packages/ui` | Librería `@fitevidence/ui`: componentes de cristal y las pantallas de la app |
| `apps/expo` | App móvil y web con Expo SDK 58 |
| `apps/next` | App web con Next.js 16 |

## Requisitos

- Node 24 LTS (`.nvmrc`). Metro y React Native 0.88 no admiten Node 25.
- pnpm 12. Sin instalarlo globalmente, usa `npx pnpm@12.23.0` en lugar de `pnpm`.

## Comandos

```bash
pnpm install
pnpm dev:mobile   # Expo: pulsa i (iOS), a (Android) o w (web)
pnpm dev:web      # Next.js en http://localhost:3000
pnpm typecheck
pnpm build
```

## Generar sesiones con el modelo

Hacen falta dos procesos, cada uno en su terminal:

```bash
uv run uvicorn api.main:app --reload          # desde la raíz del repositorio, puerto 8000
pnpm dev:web                                  # desde frontend/, http://localhost:3000
```

Tras iniciar sesión se abre el calendario (`/`), con los días marcados según tengan una rutina pendiente o completada. Al elegir un día:

- Si no tiene rutina y es hoy o un día futuro, «Generar nueva rutina» abre el formulario (`/generate?day=AAAA-MM-DD`) y guarda la rutina en ese día.
- Si ya tiene rutina, «Modificar rutina» abre el formulario relleno con su perfil y su petición (`/generate?routine=<id>`). Solo se sustituye la rutina si el modelo devuelve un plan válido; el plan nuevo empieza sin completar.

La comparación de modelos (`/metrics`) solo aparece para administradores. La demo visual está en `/demo`. Next.js reenvía `/api` a FastAPI, así que no hace falta configurar CORS.

En Expo, la app llama a `EXPO_PUBLIC_API_URL`, que por defecto es `http://localhost:8000`. En el emulador de Android usa `http://10.0.2.2:8000`, y en un móvil físico, la IP local del ordenador.

La inferencia va por OpenRouter: el `.env` de la raíz necesita `OPENROUTER_API_KEY`. El modelo se elige con `OPENROUTER_MODEL` (si no se indica, `meta-llama/llama-3.1-8b-instruct`, el modelo del baseline en OpenRouter) y el del juez con `JUDGE_MODEL`, que no tiene valor por defecto. Ver `.env.example`.

## Cómo se distribuye la librería

`@fitevidence/ui` se publica como código TypeScript, sin compilar. Metro la transpila con `babel-preset-expo` y Next.js con `transpilePackages`. Las variantes por plataforma usan extensiones: `GlassSurface.tsx` en iOS y Android, `GlassSurface.web.tsx` en web.

Next.js usa webpack (`--webpack`) porque Turbopack no aplica las extensiones `.web.*` dentro de algunas dependencias de React Native.

## Estilo común de las pantallas

Todas las pantallas se montan con las mismas piezas. Una pantalla nueva no debe escribir a mano el fondo, los títulos ni los colores de estado.

| Pieza | Para qué |
|---|---|
| `Screen` | Fondo oscuro, degradado y columna centrada. Anchos: `narrow` (acceso), `default` y `wide` (métricas). |
| `ScreenHeader` | Insignia, título, subtítulo y botones de navegación, siempre en ese orden. |
| `AccountLine` | Email del usuario y «Cerrar sesión», en todas las pantallas con sesión. |
| `SectionTitle`, `Eyebrow`, `Label`, `Body`, `Muted` | Tipografía: título de tarjeta, etiqueta en mayúsculas, etiqueta de fila, texto y texto secundario. |
| `Notice`, `StatusText` | Errores, avisos, información y éxito, con el mismo color e icono en toda la app. |
| `Inset`, `CodeBlock` | Bloque plano dentro de una tarjeta y bloque monoespaciado. |
| `Chip`, `SelectableRow` | Opciones seleccionables, cortas y en fila. |

La navegación usa botones `ghost` pequeños: «Destino →» para avanzar y «← Destino» para volver.

## Reglas para usar el cristal

- Envuelve la pantalla en `GlassProvider` y pon el fondo dentro de `GlassBackdrop`.
- `GlassBackdrop` debe ser hermano de las superficies de cristal, nunca su padre.
- Las pantallas animadas en Next.js se cargan solo en cliente (`next/dynamic` con `ssr: false`).
