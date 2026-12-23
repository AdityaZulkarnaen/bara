import Dashboard, { type Snapshot } from "./dashboard";
import sample from "../snapshot.json";

export const dynamic = "force-dynamic";

export default async function Page() {
  const url = process.env.SUPABASE_URL;
  const key = process.env.SUPABASE_PUBLISHABLE_KEY;
  let data: Snapshot = sample;
  let mode = "Arsip lokal";
  if (url && key) {
    try {
      const res = await fetch(
        url + "/rest/v1/bara_dashboard?id=eq.1&select=payload",
        {
          headers: { apikey: key },
          next: { revalidate: 300 },
          signal: AbortSignal.timeout(6000),
        },
      );
      if (!res.ok) throw Error("Supabase");
      const payload = (await res.json())[0]?.payload;
      if (
        !payload?.regions?.length ||
        !Object.keys(payload.days ?? {}).length ||
        !payload.fresh
      )
        throw Error("Snapshot");
      data = payload;
      mode = "Supabase";
    } catch {
      mode = "Koneksi gagal · arsip lokal";
    }
  }
  return <Dashboard data={data} mode={mode} />;
}
