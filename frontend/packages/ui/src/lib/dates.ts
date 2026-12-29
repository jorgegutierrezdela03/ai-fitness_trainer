function pad(value: number): string {
  return String(value).padStart(2, "0");
}

/** Local YYYY-MM-DD, the same format the server uses for `day`. */
export function dayKey(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function monthKey(year: number, month: number): string {
  return `${year}-${pad(month + 1)}`;
}

export function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function parseDay(key: string): Date {
  const [year = 0, month = 1, day = 1] = key.split("-").map(Number);
  return new Date(year, month - 1, day);
}

/** "Viernes, 18 de diciembre". */
export function formatDay(key: string): string {
  return capitalized(parseDay(key).toLocaleDateString("es-ES", { weekday: "long", day: "numeric", month: "long" }));
}

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit" });
}

/** YYYY-MM-DD keys sort as dates, so plain string comparison is enough. */
export function isPastDay(key: string, today = dayKey(new Date())): boolean {
  return key < today;
}
