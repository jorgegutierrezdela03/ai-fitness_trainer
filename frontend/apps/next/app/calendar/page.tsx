import { redirect } from "next/navigation";

/** The calendar is now the home page. Kept so old links still work. */
export default function CalendarPage() {
  redirect("/");
}
