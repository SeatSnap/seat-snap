import { useQuery } from "@tanstack/react-query";
import { listConcerts } from "./events";

export function Concerts({ mock }: { mock: boolean }) {
  const events = useQuery({
    queryKey: ["events"],
    queryFn: listConcerts,
    retry: false,
  });
  return (
    <main className="mx-auto max-w-4xl px-6 py-10 sm:px-12">
      <header className="flex items-center justify-between border-b pb-5">
        <span className="text-2xl font-black tracking-tighter">SeatSnap</span>
        {mock && (
          <span className="rounded-full bg-lime-200 px-3 py-1 text-xs font-bold">
            Mock data
          </span>
        )}
      </header>
      <h1 className="mt-16 mb-8 text-4xl font-black tracking-tight sm:text-6xl">
        Upcoming concerts
      </h1>
      {events.isPending && <p role="status">Loading concerts…</p>}
      {events.isError && (
        <p role="alert">
          Could not load concerts.{" "}
          <button
            className="cursor-pointer underline"
            onClick={() => events.refetch()}
          >
            Try again
          </button>
        </p>
      )}
      {events.isSuccess && events.data.length === 0 && (
        <p>No concerts listed yet.</p>
      )}
      {events.isSuccess && events.data.length > 0 && (
        <ul className="divide-y divide-stone-300 border-y border-stone-300">
          {events.data.map((concert) => (
            <li
              key={concert.id}
              className="grid gap-1 py-6 sm:grid-cols-[9rem_1fr_auto] sm:items-center"
            >
              <time className="font-mono text-sm" dateTime={concert.date}>
                {concert.date}
              </time>
              <strong className="text-xl">{concert.artist}</strong>
              <span>{concert.city}</span>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
