"""Casos da seção 6: digitação, acento, incompleto, homônimos, apelidos."""
from app.domain.names import normalize, player_search_text
from app.domain.player_match import Candidate, autocomplete, resolve


def cand(id, names, team, pos="Atacante"):
    return Candidate(id=id, display=names[0], team=team, position=pos,
                     variants=tuple(player_search_text(names).split(" | ")))


PLAYERS = [
    cand(1, ["Giorgian de Arrascaeta", "de Arrascaeta Giorgian", "Arrascaeta"], "Flamengo", "Meio-campista"),
    cand(2, ["Gabriel Verón", "Veron Gabriel"], "Cruzeiro"),
    cand(3, ["Pedro Raul"], "Corinthians"),
    cand(4, ["Pedro Rocha"], "Coritiba"),
    cand(5, ["Pedro Ferreira"], "São Paulo", "Meio-campista"),
    cand(6, ["Gabriel"], "Bragantino", "Meio-campista"),
    cand(7, ["Gabriel"], "Palmeiras", "Defensor"),
    cand(8, ["Hulk", "Givanildo Vieira de Sousa"], "Fluminense"),
    cand(9, ["Neymar", "Neymar Jr"], "Santos"),
    cand(10, ["Gabriel Barbosa", "Gabigol"], "Santos"),
    cand(11, ["Arrascaeta Silva"], "Remo"),
]


def test_typo_returns_suggestions_not_accepted():
    r = resolve("Arrascaetaa", PLAYERS)
    assert r.status == "suggestions"
    assert r.suggestions[0].id == 1
    assert len(r.suggestions) <= 5


def test_accent_insensitive_exact():
    assert resolve("Gabriel Veron", PLAYERS).player.id == 2
    assert resolve("gabriel verón", PLAYERS).player.id == 2
    assert resolve("  GABRIEL   VERÓN ", PLAYERS).player.id == 2


def test_surname_only_suggests():
    r = resolve("Veron", PLAYERS)
    assert r.status == "suggestions" and r.suggestions[0].id == 2


def test_incomplete_name_suggests_options():
    r = resolve("Pedro", PLAYERS)
    assert r.status == "suggestions"
    assert {c.id for c in r.suggestions} >= {3, 4, 5}


def test_homonyms_require_choice_with_club():
    r = resolve("Gabriel", PLAYERS)
    assert r.status == "suggestions"
    assert [c.id for c in r.suggestions[:2]] == [6, 7]  # os dois "Gabriel" exatos primeiro
    assert {c.team for c in r.suggestions[:2]} == {"Bragantino", "Palmeiras"}


def test_aliases():
    assert resolve("Hulk", PLAYERS).player.id == 8
    assert resolve("Givanildo Vieira de Sousa", PLAYERS).player.id == 8
    assert resolve("gabigol", PLAYERS).player.id == 10
    assert resolve("Neymar Jr.", PLAYERS).player.id == 9


def test_exact_unique_single_word_accepted():
    assert resolve("Neymar", PLAYERS).player.id == 9


def test_single_word_shared_with_other_player_is_not_accepted():
    # "Arrascaeta" é apelido do id 1, mas também está no nome do id 11
    r = resolve("Arrascaeta", PLAYERS)
    assert r.status == "suggestions" and r.suggestions[0].id == 1


def test_not_found_and_too_short():
    assert resolve("Zzzzxxq", PLAYERS).status == "not_found"
    assert resolve("a", PLAYERS).status == "too_short"


def test_max_five_suggestions():
    many = [cand(100 + i, [f"Pedro Silva{i}"], "X") for i in range(10)]
    assert len(resolve("Pedro Silv", many).suggestions) == 5


def test_autocomplete_from_third_char():
    assert autocomplete("ne", PLAYERS) == []
    assert autocomplete("ney", PLAYERS)[0].id == 9
    ids = [c.id for c in autocomplete("ped", PLAYERS)]
    assert set(ids[:3]) == {3, 4, 5}
    assert autocomplete("verón", PLAYERS)[0].id == 2


def test_normalize_used_consistently():
    assert normalize("Verón") == "veron"
