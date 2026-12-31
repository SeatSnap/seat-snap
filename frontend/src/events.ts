// Provisional display fields until the gateway publishes its event schema.
export interface Concert {
  id: string;
  artist: string;
  city: string;
  date: string;
}

function isConcert(value: unknown): value is Concert {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return ["id", "artist", "city", "date"].every(
    (key) => typeof row[key] === "string" && row[key].length > 0,
  );
}

export async function listConcerts(): Promise<Concert[]> {
  const response = await fetch("/api/events");
  if (!response.ok) throw new Error("Could not load concerts.");
  const data: unknown = await response.json();
  if (!Array.isArray(data) || !data.every(isConcert)) {
    throw new Error("Unexpected concert format.");
  }
  return data;
}
