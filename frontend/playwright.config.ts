import { defineConfig, devices } from "@playwright/test";

// Pré-requisito: backend (8080) com banco preparado por backend/scripts/e2e_seed.py e
// o frontend rodando em http://localhost:3000 (veja o README).
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  use: { baseURL: process.env.E2E_BASE_URL || "http://localhost:3000", locale: "pt-BR", timezoneId: "America/Sao_Paulo" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "celular", use: { ...devices["Pixel 7"] }, grep: /@mobile/ },
  ],
});
