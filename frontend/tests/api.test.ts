import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

describe("api", () => {
  it("usa a mensagem em pt-BR do servidor", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 409, json: async () => ({ detail: "Prazo encerrado.", code: "prazo_encerrado" }) })));
    await expect(api("/api/answers")).rejects.toMatchObject({ message: "Prazo encerrado.", status: 409, code: "prazo_encerrado" });
  });
  it("junta erros de validação por campo", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 422, json: async () => ({ detail: "Dados inválidos.", erros: [{ campo: "email", mensagem: "E-mail inválido." }] }) })));
    await expect(api("/api/auth/register")).rejects.toThrow("Dados inválidos. E-mail inválido.");
  });
  it("falha de rede vira mensagem amigável", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const e = (await api("/x").catch((x: unknown) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.message).toContain("Verifique sua conexão");
  });
});
