import { http, HttpResponse } from "msw";
import type { Concert } from "../events";

const concerts: Concert[] = [
  {
    id: "6bf3931c-f3e0-4901-ba64-247f1266dca3",
    artist: "The Paper Moons",
    city: "Bucharest",
    date: "2027-03-12",
  },
  {
    id: "cc67ac32-5b96-43b7-8eee-7ea980f32ecf",
    artist: "North Window",
    city: "Cluj-Napoca",
    date: "2027-03-20",
  },
  {
    id: "b10730f0-8266-42c1-8f25-762cfddb7583",
    artist: "Stereo Orchard",
    city: "Timișoara",
    date: "2027-04-04",
  },
];

export const handlers = [
  http.get("/api/events", () => HttpResponse.json(concerts)),
];
