import { createRoot } from "react-dom/client";
import { wake } from "./api.ts";
import { App } from "./App.tsx";
import "./styles.css";

wake();
createRoot(document.getElementById("root")!).render(<App />);
