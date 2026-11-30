"""Seed dos 20 clubes da Série A 2026 (IDs reais do Flashscore).

O script `python -m app.cli.manage import-teams` confere esta lista contra
/tournaments/standings e avisa se algum clube mudou (ex.: nova temporada)."""

TEAMS_2026 = [
    # flashscore_id, nome pt-BR, nome no Flashscore, sigla, slug do link
    ("WjxY29qB", "Flamengo", "Flamengo RJ", "FLA", "flamengo-rj"),
    ("hMn9FTbH", "Palmeiras", "Palmeiras", "PAL", "palmeiras"),
    ("0SwtclaU", "Cruzeiro", "Cruzeiro", "CRU", "cruzeiro"),
    ("EV9L3kU4", "Fluminense", "Fluminense", "FLU", "fluminense"),
    ("UoAxb1Tq", "Athletico-PR", "Athletico-PR", "CAP", "athletico-pr"),
    ("UeD7XtzM", "Bahia", "Bahia", "BAH", "bahia"),
    ("n3QdnjFB", "Santos", "Santos", "SAN", "santos"),
    ("hGLC5Bah", "Atlético-MG", "Atletico-MG", "CAM", "atletico-mg"),
    ("jwKvKhGa", "Bragantino", "Bragantino", "RBB", "bragantino"),
    ("2RABlYFn", "Vasco", "Vasco", "VAS", "vasco"),
    ("QgP0oAUH", "São Paulo", "Sao Paulo", "SAO", "sao-paulo"),
    ("KGO4pUqO", "Coritiba", "Coritiba", "CFC", "coritiba"),
    ("8bSbHipn", "Vitória", "Vitoria", "VIT", "vitoria"),
    ("QBGfQbSe", "Corinthians", "Corinthians", "COR", "corinthians"),
    ("pQ8ryEe7", "Mirassol", "Mirassol", "MIR", "mirassol"),
    ("jXzWoWa5", "Botafogo", "Botafogo RJ", "BOT", "botafogo-rj"),
    ("tSCiHj0I", "Internacional", "Internacional", "INT", "internacional"),
    ("E1EFmhVh", "Grêmio", "Gremio", "GRE", "gremio"),
    ("2i0B6Zul", "Remo", "Remo", "REM", "remo"),
    ("jcQV3XP6", "Chapecoense", "Chapecoense-SC", "CHA", "chapecoense-sc"),
]

# Nome pt-BR para clubes que entrarem em temporadas futuras (fallback: nome do Flashscore)
PT_BR_NAMES = {fs: pt for _, pt, fs, _, _ in TEAMS_2026}
PT_BR_NAMES.update({
    "Ceara": "Ceará", "Sport Recife": "Sport", "Fortaleza": "Fortaleza", "Juventude": "Juventude",
    "Goias": "Goiás", "Cuiaba": "Cuiabá", "America MG": "América-MG", "Avai": "Avaí",
})

# Clássicos (para escolher o jogo destaque do placar exato)
CLASSICOS = {
    frozenset({"Flamengo", "Fluminense"}), frozenset({"Flamengo", "Vasco"}),
    frozenset({"Flamengo", "Botafogo"}), frozenset({"Fluminense", "Vasco"}),
    frozenset({"Fluminense", "Botafogo"}), frozenset({"Vasco", "Botafogo"}),
    frozenset({"Corinthians", "Palmeiras"}), frozenset({"Corinthians", "São Paulo"}),
    frozenset({"Corinthians", "Santos"}), frozenset({"Palmeiras", "São Paulo"}),
    frozenset({"Palmeiras", "Santos"}), frozenset({"São Paulo", "Santos"}),
    frozenset({"Grêmio", "Internacional"}), frozenset({"Atlético-MG", "Cruzeiro"}),
    frozenset({"Athletico-PR", "Coritiba"}), frozenset({"Bahia", "Vitória"}),
    frozenset({"Flamengo", "Palmeiras"}), frozenset({"Flamengo", "Corinthians"}),
}

# Apelidos iniciais (o admin pode cadastrar mais no painel)
INITIAL_ALIASES = {
    "lKBIrwVE": ["Givanildo Vieira de Sousa"],  # Hulk
    "foizdExt": ["Arrascaeta", "De Arrascaeta"],
    "jNOPwl3h": ["Neymar Jr", "Neymar Junior"],
    "08kDzY6h": ["Gabigol"],
    "OnKwxa8P": ["Pedro Guilherme"],
}
