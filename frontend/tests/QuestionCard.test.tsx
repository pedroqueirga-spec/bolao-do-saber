import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { QuestionCard } from "@/components/QuestionCard";
import type { QuestionT } from "@/lib/types";
import { formatCountdown } from "@/lib/format";

const base: QuestionT = {
  id: 1, position: 1, statement: "Haverá mais de duas expulsões na rodada?", answer_type: "yes_no",
  options: [{ value: "sim", label: "Sim" }, { value: "nao", label: "Não" }], points: 10, rule_text: "Conta vermelho direto e segundo amarelo.",
  lock_at: null, lock_local: "02/12/2026 21:30", seconds_to_lock: 3600, state: "aberta", state_label: "Aberta", matches: [],
};

describe("QuestionCard", () => {
  it("pergunta Sim/Não aberta usa radiogroup acessível", async () => {
    const onChange = vi.fn();
    render(<QuestionCard q={base} value={null} onChange={onChange} />);
    expect(screen.getByRole("radiogroup")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Sim"));
    expect(onChange).toHaveBeenCalledWith({ choice: "sim" });
    expect(screen.getByText("Aberta")).toBeInTheDocument();
    expect(screen.getByText("10 pts")).toBeInTheDocument();
  });

  it("placar exato tem dois campos com o nome dos times", async () => {
    const onChange = vi.fn();
    render(<QuestionCard q={{ ...base, answer_type: "score", options: null, home: "Flamengo", away: "Vasco" }} value={null} onChange={onChange} />);
    await userEvent.type(screen.getByLabelText("Flamengo"), "2");
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ home: 2, incomplete: true }));
    expect(screen.getByLabelText("Vasco")).toBeInTheDocument();
  });

  it("número oferece de 0 até o máximo da rodada", () => {
    render(<QuestionCard q={{ ...base, answer_type: "number", options: null, min: 0, max: 11 }} value={null} onChange={() => {}} />);
    expect(screen.getAllByRole("option")).toHaveLength(13); // "Escolha…" + 0..11
  });

  it("travada mostra a resposta salva, sem campos", () => {
    render(<QuestionCard q={{ ...base, state: "travada", state_label: "Travada", my_answer_display: "Não" }} value={null} />);
    expect(screen.queryByRole("radiogroup")).not.toBeInTheDocument();
    expect(screen.getByText("Não")).toBeInTheDocument();
  });

  it("corrigida mostra gabarito e pontos", () => {
    render(<QuestionCard q={{ ...base, state: "corrigida", state_label: "Corrigida", my_answer_display: "Sim",
      correct_display: "Sim (3 expulsões)", my_correct: true, my_points: 10 }} value={null} />);
    expect(screen.getByText("Sim (3 expulsões)")).toBeInTheDocument();
    expect(screen.getByText(/✔ \+10 pts/)).toBeInTheDocument();
  });

  it("pendente explica a regra de jogo adiado", () => {
    render(<QuestionCard q={{ ...base, state: "pendente", state_label: "Pendente (jogo adiado)" }} value={null} />);
    expect(screen.getByText(/rodada mais próxima da nova data/)).toBeInTheDocument();
  });
});

describe("formatCountdown", () => {
  it("formata em pt-BR", () => {
    expect(formatCountdown(0)).toBe("encerrado");
    expect(formatCountdown(65)).toBe("1min 05s");
    expect(formatCountdown(3 * 3600 + 120)).toBe("3h 2min");
    expect(formatCountdown(2 * 86400 + 3600)).toBe("2d 1h 0min");
  });
});
