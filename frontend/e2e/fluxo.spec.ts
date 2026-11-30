import { expect, type Page, test } from "@playwright/test";

async function login(page: Page, email: string, password: string) {
  await page.goto("/entrar");
  await page.getByLabel("E-mail").fill(email);
  await page.getByLabel("Senha").fill(password);
  await page.getByRole("button", { name: "Entrar" }).click();
}

test.describe.serial("rodada completa", () => {
  test("admin revisa, edita, troca, pré-visualiza e publica a Rodada 38", async ({ page }) => {
    await login(page, "admin@exemplo.com.br", "AdminForte#2026");
    await expect(page.getByRole("heading", { name: "Painel do administrador" })).toBeVisible();
    await page.getByRole("link", { name: /Rodada 38: Revisar rascunho/ }).click();
    await expect(page.getByRole("heading", { name: "Rodada 38" })).toBeVisible();
    await expect(page.getByText("Aprovadas: 0/10")).toBeVisible();
    await expect(page.getByRole("button", { name: "Publicar rodada" })).toBeDisabled();

    // rejeitar e trocar a última pergunta
    const first = page.locator(".card", { has: page.getByRole("button", { name: "Rejeitar e trocar" }) }).last();
    const before = await first.locator("p.font-semibold").textContent();
    await first.getByRole("button", { name: "Rejeitar e trocar" }).click();
    await expect(page.getByText("Pergunta rejeitada e trocada por outra gerada.")).toBeVisible();
    await expect(page.getByText(before!, { exact: true }).first()).toBeHidden();

    // editar o enunciado de uma pergunta
    await page.getByRole("button", { name: "Editar" }).nth(1).click();
    const box = page.getByLabel("Enunciado");
    await box.fill("Teremos mais de duas expulsões nesta rodada?");
    await page.getByRole("button", { name: /Salvar \(volta para rascunho\)/ }).click();
    await expect(page.getByText("Pergunta editada. Aprove de novo para publicar.")).toBeVisible();

    // aprovar as 10
    for (let i = 0; i < 10; i++) {
      await page.getByRole("button", { name: "Aprovar", exact: true }).first().click();
      await expect(page.getByText(`Aprovadas: ${i + 1}/10`)).toBeVisible();
    }
    await page.getByRole("button", { name: "Pré-visualizar" }).click();
    await expect(page.getByText("Pré-visualização (como o participante verá)")).toBeVisible();
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "Publicar rodada" }).click();
    await expect(page.getByText(/Rodada 38 publicada/)).toBeVisible();
  });

  test("participante responde, inclusive jogador com 'Você quis dizer…?'", async ({ page }) => {
    await login(page, "jogador@exemplo.com.br", "Jogador#2026");
    await expect(page.getByText(/Rodada 38 — Aberta/)).toBeVisible();
    await page.getByRole("link", { name: "Responder agora" }).click();
    await expect(page.getByRole("heading", { name: "Rodada 38" })).toBeVisible();
    await expect(page.getByText("Perguntas da rodada travam em")).toBeVisible();

    // todas as perguntas de Sim/Não: escolhe "Sim"
    const groups = page.getByRole("radiogroup");
    const n = await groups.count();
    for (let i = 0; i < n; i++) await groups.nth(i).locator("label").first().click();

    // placar exato, se houver
    const score = page.locator("article", { has: page.getByText(/placar exato/) }).first();
    await score.locator("input[type=number]").first().fill("2");
    await score.locator("input[type=number]").last().fill("1");

    // pergunta de jogador: digitação errada -> sugestões -> escolhe
    const playerQ = page.locator("article", { has: page.getByPlaceholder("Digite o nome do jogador") }).first();
    await expect(playerQ).toHaveCount(1);
    // autocomplete a partir do 3º caractere
    await playerQ.getByPlaceholder("Digite o nome do jogador").fill("Neym");
    await expect(playerQ.getByRole("option", { name: /Neymar/ })).toBeVisible();
    // digitação errada: não aceita direto, mostra sugestões
    await playerQ.getByPlaceholder("Digite o nome do jogador").fill("Arrascaetaa");
    await playerQ.getByRole("button", { name: "Confirmar" }).click();
    await expect(playerQ.getByText("Você quis dizer…?")).toBeVisible();
    await expect(playerQ.getByRole("button", { name: /Nenhum desses/ })).toBeVisible();
    await playerQ.getByRole("button", { name: /Arrascaeta/ }).first().click();
    await expect(page.getByText(/Arrascaeta.*\(Flamengo\)/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Trocar jogador" })).toBeVisible();

    await page.getByRole("button", { name: /Salvar respostas/ }).click();
    await expect(page.getByText(/resposta\(s\) salva\(s\)/)).toBeVisible();

    // recarrega: as respostas continuam lá
    await page.reload();
    await expect(page.getByRole("heading", { name: "Rodada 38" })).toBeVisible();
    await expect(page.getByText(/Arrascaeta.*Flamengo/)).toBeVisible();
    await expect(score.locator("input[type=number]").first()).toHaveValue("2");
    await expect(score.locator("input[type=number]").last()).toHaveValue("1");
    await expect(page.getByRole("radiogroup").first().locator("input:checked")).toHaveCount(1);
  });
});

test("cadastro mostra confirmação por e-mail", async ({ page }) => {
  await page.goto("/cadastro");
  await page.getByLabel(/Apelido/).fill(`Novo ${Date.now() % 100000}`);
  await page.getByLabel("E-mail").fill(`novo${Date.now()}@exemplo.com.br`);
  await page.getByLabel("Senha").fill("SenhaForte#1");
  await page.getByRole("button", { name: "Criar conta" }).click();
  await expect(page.locator("main [role=alert]")).toContainText("aceitar os Termos");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Criar conta" }).click();
  await expect(page.getByText(/Enviamos um link de confirmação/)).toBeVisible();
});

test("login errado mostra mensagem genérica", async ({ page }) => {
  await login(page, "jogador@exemplo.com.br", "senha-errada");
  await expect(page.locator("main [role=alert]")).toHaveText("E-mail ou senha incorretos.");
});

test("páginas públicas em pt-BR com título e idioma", async ({ page }) => {
  for (const [path, h1] of [["/regulamento", "Regulamento"], ["/ranking", "Ranking"], ["/termos", "Termos de Uso"], ["/privacidade", "Política de Privacidade"]]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1, name: h1 })).toBeVisible();
  }
  await expect(page.locator("html")).toHaveAttribute("lang", "pt-BR");
  await page.goto("/regulamento");
  await expect(page.getByText(/gol contra não conta/)).toBeVisible();
});

test("celular: menu funciona e não há rolagem horizontal @mobile", async ({ page }) => {
  await page.goto("/");
  const menu = page.getByRole("button", { name: "Menu" });
  if (await menu.isVisible()) {
    await menu.click();
    await expect(page.getByRole("link", { name: "Regulamento" }).first()).toBeVisible();
  }
  for (const path of ["/", "/rodada/38", "/ranking", "/regulamento", "/cadastro"]) {
    await page.goto(path);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `rolagem horizontal em ${path}`).toBeLessThanOrEqual(0);
  }
});
