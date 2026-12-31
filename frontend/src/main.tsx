import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Routes, Route } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Concerts } from "./Concerts";
import "./styles.css";

const root = createRoot(document.getElementById("root")!);
const client = new QueryClient();
const mock = import.meta.env.DEV && import.meta.env.MODE === "mock";

async function start() {
  if (mock) {
    const { setupWorker } = await import("msw/browser");
    const { handlers } = await import("./mocks/handlers");
    await setupWorker(...handlers).start({ onUnhandledRequest: "bypass" });
  }
  root.render(
    <StrictMode>
      <QueryClientProvider client={client}>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Concerts mock={mock} />} />
            <Route path="*" element={<a href="/">Back to concerts</a>} />
          </Routes>
        </BrowserRouter>
      </QueryClientProvider>
    </StrictMode>,
  );
}

start().catch((error) => {
  console.error(error);
  root.render(
    <p>SeatSnap could not start. Check the browser console and reload.</p>,
  );
});
