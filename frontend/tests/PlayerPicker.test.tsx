import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PlayerPicker } from "@/components/PlayerPicker";

const ARRASCAETA = { id: 1, name: "Giorgian de Arrascaeta", team: "Flamengo", position: "Meio-campista", photo_url: null, active: true };
const OUTRO = { id: 2, name: "Arrascaeta Silva", team: "Remo", position: "Atacante", photo_url: null, active: true };

function mockFetch(routes: Record<string, unknown>) {
  const fn = vi.fn(async (url: string) => {
    const key = Object.keys(routes).find((k) => url.startsWith(k));
    return { ok: true, status: 200, json: async () => (key ? routes[key] : {}) } as Response;
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("PlayerPicker", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }));
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("só busca autocomplete a partir do 3º caractere", async () => {
    const f = mockFetch({ "/api/players/autocomplete": { results: [ARRASCAETA] } });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PlayerPicker value={null} onChange={() => {}} />);
    const input = screen.getByRole("combobox");
    await user.type(input, "ar");
    await act(async () => { vi.advanceTimersByTime(300); });
    expect(f).not.toHaveBeenCalled();
    await user.type(input, "r");
    await act(async () => { vi.advanceTimersByTime(300); });
    await waitFor(() => expect(screen.getByRole("option")).toHaveTextContent("Giorgian de Arrascaeta"));
    expect(f.mock.calls[0][0]).toContain("q=arr");
  });

  it("mostra 'Você quis dizer…?' e devolve sempre o ID escolhido", async () => {
    mockFetch({
      "/api/players/autocomplete": { results: [] },
      "/api/players/resolve": { status: "suggestions", message: "Você quis dizer…?", player: null, suggestions: [ARRASCAETA, OUTRO] },
    });
    const onChange = vi.fn();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PlayerPicker value={null} onChange={onChange} />);
    await user.type(screen.getByRole("combobox"), "Arrascaetaa{Enter}");
    await waitFor(() => expect(screen.getByText("Você quis dizer…?")).toBeInTheDocument());
    expect(screen.getByText("Flamengo · Meio-campista")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Giorgian de Arrascaeta/ }));
    expect(onChange).toHaveBeenCalledWith(ARRASCAETA);
  });

  it("'Nenhum desses — digitar de novo' limpa e devolve o foco", async () => {
    mockFetch({
      "/api/players/autocomplete": { results: [] },
      "/api/players/resolve": { status: "suggestions", message: "Você quis dizer…?", player: null, suggestions: [OUTRO] },
    });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PlayerPicker value={null} onChange={() => {}} />);
    const input = screen.getByRole("combobox");
    await user.type(input, "Pedro{Enter}");
    await user.click(await screen.findByRole("button", { name: /Nenhum desses/ }));
    expect(input).toHaveValue("");
    expect(input).toHaveFocus();
    expect(screen.queryByText("Arrascaeta Silva")).not.toBeInTheDocument();
  });

  it("aceita direto quando há correspondência exata única", async () => {
    mockFetch({ "/api/players/autocomplete": { results: [] },
      "/api/players/resolve": { status: "ok", message: "", player: ARRASCAETA, suggestions: [] } });
    const onChange = vi.fn();
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PlayerPicker value={null} onChange={onChange} />);
    await user.type(screen.getByRole("combobox"), "giorgian de arrascaeta");
    await user.click(screen.getByRole("button", { name: "Confirmar" }));
    await waitFor(() => expect(onChange).toHaveBeenCalledWith(ARRASCAETA));
  });

  it("mostra mensagem de não encontrado", async () => {
    mockFetch({ "/api/players/autocomplete": { results: [] },
      "/api/players/resolve": { status: "not_found", message: "Não encontramos nenhum jogador com esse nome.", player: null, suggestions: [] } });
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    render(<PlayerPicker value={null} onChange={() => {}} />);
    await user.type(screen.getByRole("combobox"), "Zzzz{Enter}");
    expect(await screen.findByRole("status")).toHaveTextContent("Não encontramos");
  });
});
