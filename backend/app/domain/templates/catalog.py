"""Banco inicial de modelos de pergunta (12), cada um com variantes de enunciado
(para não repetir em rodadas consecutivas) e função de correção explícita."""
from __future__ import annotations

from app.domain.facts import RoundFacts
from app.domain.templates.base import (
    YES_NO, GenerationContext, MatchInfo, Solution, Template, register,
)

ADIADOS = " Jogos adiados para fora da rodada não entram na conta."


def _yes_no(flag: bool, detail: str) -> Solution:
    v = "sim" if flag else "nao"
    return Solution("ok", {"choice": v}, f"{'Sim' if flag else 'Não'} ({detail})",
                    accept=lambda a, v=v: a.get("choice") == v)


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _match_or_defer(facts: RoundFacts, match_id: int):
    m = facts.match(match_id)
    if m is None or not m.played:
        return None, Solution("deferred", reason="jogo ainda não disputado")
    return m, None


# 1 ---------------------------------------------------------------------------
@register
class ArtilheiroRodada(Template):
    key = "artilheiro_rodada"
    name = "Jogador que fará mais gols na rodada"
    answer_type = "player"
    category = "gols"
    default_points = 15

    PHRASES = ["Qual jogador fará mais gols nesta rodada?", "Quem será o artilheiro desta rodada?"]

    def rule(self, single_rule: str) -> str:
        base = ("Vale o jogador com mais gols na rodada (gols contra não contam; gols de pênalti contam). "
                "Em caso de empate no topo, acerta quem cravou qualquer um dos empatados.")
        if single_rule == "any_scorer":
            return base + " Se ninguém fizer mais de 1 gol, vale qualquer jogador que tenha marcado." + ADIADOS
        return base + " Se ninguém fizer mais de 1 gol, a pergunta é anulada." + ADIADOS

    def variants(self, ctx, rng):
        single = ctx.config.get("top_scorer_single_goal_rule", "any_scorer")
        return [self.draft(ctx, p, params={"single_goal_rule": single}, rule=self.rule(single), variant=str(i))
                for i, p in enumerate(self.PHRASES)]

    def solve(self, q, facts, config):
        goals = facts.goals_by_player()
        if not goals:
            return Solution("void", reason="nenhum gol de jogador na rodada")
        top = max(goals.values())
        if top == 1 and q.params.get("single_goal_rule", "any_scorer") == "void":
            return Solution("void", reason="ninguém fez mais de 1 gol")
        ids = sorted(p for p, g in goals.items() if g == top)
        if len(ids) > 6:
            display = (f"Qualquer jogador que marcou: {len(ids)} jogadores empatados com "
                       f"{_plural(top, 'gol', 'gols')}")
        else:
            names = ", ".join(facts.player_names.get(p, f"#{p}") for p in ids)
            display = f"{names} ({_plural(top, 'gol', 'gols')})"
        return Solution("ok", {"player_ids": ids}, display,
                        accept=lambda a, s=set(ids): a.get("player_id") in s)


# 2 ---------------------------------------------------------------------------
@register
class Expulsoes(Template):
    key = "expulsoes"
    name = "Número de expulsões na rodada"
    answer_type = "yes_no"
    category = "cartoes"

    VARIANTS = [(3, "Haverá mais de duas expulsões na rodada?"),
                (1, "Haverá pelo menos uma expulsão na rodada?"),
                (4, "Haverá mais de três expulsões na rodada?")]

    def variants(self, ctx, rng):
        rule = ("Conta cartão vermelho direto e segundo amarelo, inclusive de jogador no banco." + ADIADOS)
        return [self.draft(ctx, s, options=YES_NO, params={"min_reds": k}, rule=rule, variant=str(k))
                for k, s in self.VARIANTS]

    def solve(self, q, facts, config):
        n = facts.red_cards()
        return _yes_no(n >= q.params["min_reds"], _plural(n, "expulsão", "expulsões"))


# 3 ---------------------------------------------------------------------------
def parse_bands(spec: str) -> list[list]:
    out = []
    for part in spec.split(","):
        part = part.strip()
        if part.endswith("+"):
            out.append([int(part[:-1]), None])
        else:
            lo, hi = part.split("-")
            out.append([int(lo), int(hi)])
    return out


def band_label(lo: int, hi: int | None) -> str:
    return f"{lo} ou mais" if hi is None else f"{lo} a {hi}"


@register
class TotalGols(Template):
    key = "total_gols"
    name = "Total de gols da rodada (faixas)"
    answer_type = "choice"
    category = "gols"
    default_points = 15

    def variants(self, ctx, rng):
        specs = [(ctx.config.get("total_goals_bands", "0-15,16-20,21-25,26+"),
                  "Quantos gols a rodada terá no total?"),
                 ("0-18,19-22,23-26,27+", "Somando todos os jogos, quantos gols serão marcados na rodada?")]
        out = []
        for i, (spec, statement) in enumerate(specs):
            bands = parse_bands(spec)
            opts = [{"value": f"{lo}-{'' if hi is None else hi}", "label": band_label(lo, hi)} for lo, hi in bands]
            out.append(self.draft(ctx, statement, options=opts, params={"bands": bands}, variant=str(i),
                                  rule="Soma dos placares oficiais de todos os jogos da rodada "
                                       "(gols contra contam)." + ADIADOS))
        return out

    def solve(self, q, facts, config):
        total = facts.total_goals()
        for lo, hi in q.params["bands"]:
            if total >= lo and (hi is None or total <= hi):
                v = f"{lo}-{'' if hi is None else hi}"
                return Solution("ok", {"choice": v}, f"{band_label(lo, hi)} ({_plural(total, 'gol', 'gols')})",
                                accept=lambda a, v=v: a.get("choice") == v)
        return Solution("void", reason="total fora das faixas")


# 4 ---------------------------------------------------------------------------
def highlight_matches(ctx: GenerationContext) -> list[MatchInfo]:
    """Jogos de destaque: clássicos primeiro, depois confrontos entre os mais bem colocados."""
    pos = {t: i for i, t in enumerate(ctx.standings)}
    big = len(ctx.standings) or 20

    def weight(m: MatchInfo):
        return (not m.is_classic, pos.get(m.home_team_id, big) + pos.get(m.away_team_id, big), m.id)
    return sorted(ctx.matches, key=weight)


@register
class PlacarExato(Template):
    key = "placar_exato"
    name = "Placar exato do jogo destaque"
    answer_type = "score"
    scope = "match"
    category = "resultado"
    default_points = 25

    def variants(self, ctx, rng):
        out = []
        for m in highlight_matches(ctx)[:4]:
            out.append(self.draft(ctx, f"Qual será o placar exato de {m.label}?",
                                  params={"match_id": m.id, "home": m.home_name, "away": m.away_name},
                                  match_ids=[m.id], variant=str(m.id),
                                  points=ctx.points.get(self.key, ctx.config.get("exact_score_points", 25)),
                                  rule="Acerta quem cravar o placar oficial do tempo regulamentar + acréscimos. "
                                       "Se o jogo for adiado, a pergunta fica pendente e os pontos entram na "
                                       "rodada mais próxima da data em que o jogo for disputado."))
        return out

    def solve(self, q, facts, config):
        m, pending = _match_or_defer(facts, q.params["match_id"])
        if pending:
            return pending
        h, a = m.home_score, m.away_score
        return Solution("ok", {"home": h, "away": a}, f"{m.home_name} {h} x {a} {m.away_name}",
                        accept=lambda v: v.get("home") == h and v.get("away") == a)


# 5 ---------------------------------------------------------------------------
@register
class ZeroAZero(Template):
    key = "zero_a_zero"
    name = "Jogo sem gols / goleada"
    answer_type = "yes_no"
    category = "resultado"

    def variants(self, ctx, rng):
        return [
            self.draft(ctx, "Algum jogo terminará 0 a 0?", options=YES_NO, variant="00",
                       params={"metric": "scoreless", "min": 1}, rule="Placar final oficial." + ADIADOS),
            self.draft(ctx, "Pelo menos dois jogos terminarão 0 a 0?", options=YES_NO, variant="00x2",
                       params={"metric": "scoreless", "min": 2}, rule="Placar final oficial." + ADIADOS),
            self.draft(ctx, "Algum time vencerá por 3 ou mais gols de diferença?", options=YES_NO,
                       variant="goleada", params={"metric": "margin", "min": 3},
                       rule="Diferença no placar final oficial." + ADIADOS),
        ]

    def solve(self, q, facts, config):
        if q.params["metric"] == "scoreless":
            n = facts.scoreless_draws()
            return _yes_no(n >= q.params["min"], _plural(n, "jogo 0 a 0", "jogos 0 a 0"))
        big = max((abs(m.home_score - m.away_score) for m in facts.played), default=0)
        return _yes_no(big >= q.params["min"], f"maior diferença: {_plural(big, 'gol', 'gols')}")


# 6 ---------------------------------------------------------------------------
@register
class TimeMaisGols(Template):
    key = "time_mais_gols"
    name = "Time que fará (ou sofrerá) mais gols"
    answer_type = "choice"
    category = "gols"

    def variants(self, ctx, rng):
        teams = sorted({(m.home_team_id, m.home_name) for m in ctx.matches}
                       | {(m.away_team_id, m.away_name) for m in ctx.matches}, key=lambda t: t[1])
        opts = [{"value": str(t), "label": n} for t, n in teams]
        rule = "Gols do placar oficial (gols contra a favor contam). Empate no topo: vale qualquer um dos empatados."
        return [
            self.draft(ctx, "Qual time fará mais gols na rodada?", options=opts, params={"metric": "scored"},
                       rule=rule + ADIADOS, variant="scored"),
            self.draft(ctx, "Qual time sofrerá mais gols na rodada?", options=opts, params={"metric": "conceded"},
                       rule=rule + ADIADOS, variant="conceded"),
        ]

    def solve(self, q, facts, config):
        if not facts.played:
            return Solution("void", reason="nenhum jogo disputado")
        c = facts.goals_scored_by_team() if q.params["metric"] == "scored" else facts.goals_conceded_by_team()
        valid = {int(o["value"]) for o in q.options}
        c = {t: g for t, g in c.items() if t in valid}
        top = max(c.values())
        ids = sorted(t for t, g in c.items() if g == top)
        label = {int(o["value"]): o["label"] for o in q.options}
        names = ", ".join(label[t] for t in ids)
        return Solution("ok", {"choices": [str(t) for t in ids]}, f"{names} ({_plural(top, 'gol', 'gols')})",
                        accept=lambda a, s={str(t) for t in ids}: a.get("choice") in s)


# 7 ---------------------------------------------------------------------------
@register
class Penalti(Template):
    key = "gol_penalti"
    name = "Pênaltis na rodada"
    answer_type = "yes_no"
    category = "gols"

    def variants(self, ctx, rng):
        r = "Só pênaltis no tempo regulamentar + acréscimos." + ADIADOS
        return [
            self.draft(ctx, "Haverá gol de pênalti na rodada?", options=YES_NO, rule=r,
                       params={"metric": "scored", "min": 1}, variant="1"),
            self.draft(ctx, "Haverá pelo menos dois gols de pênalti na rodada?", options=YES_NO, rule=r,
                       params={"metric": "scored", "min": 2}, variant="2"),
            self.draft(ctx, "Algum pênalti será desperdiçado na rodada?", options=YES_NO,
                       rule="Pênalti perdido ou defendido no tempo regulamentar + acréscimos." + ADIADOS,
                       params={"metric": "missed", "min": 1}, variant="missed"),
        ]

    def solve(self, q, facts, config):
        if q.params["metric"] == "missed":
            n = facts.penalties_missed()
            return _yes_no(n >= q.params["min"], _plural(n, "pênalti perdido", "pênaltis perdidos"))
        n = facts.penalty_goals()
        return _yes_no(n >= q.params["min"], _plural(n, "gol de pênalti", "gols de pênalti"))


# 8 ---------------------------------------------------------------------------
@register
class Mandantes(Template):
    key = "mandantes_vencem"
    name = "Quantos mandantes / visitantes vencerão / empates"
    answer_type = "number"
    category = "resultado"

    def variants(self, ctx, rng):
        n = len(ctx.matches)
        r = f"Responda de 0 a {n}. Resultado oficial do placar final." + ADIADOS
        return [self.draft(ctx, s, params={"metric": k, "min": 0, "max": n}, rule=r, variant=k)
                for k, s in (("home", "Quantos mandantes vencerão?"), ("away", "Quantos visitantes vencerão?"),
                             ("draw", "Quantos jogos terminarão empatados?"))]

    def solve(self, q, facts, config):
        n = facts.results()[q.params["metric"]]
        what = {"home": ("vitória de mandante", "vitórias de mandantes"),
                "away": ("vitória de visitante", "vitórias de visitantes"),
                "draw": ("empate", "empates")}[q.params["metric"]]
        return Solution("ok", {"number": n}, _plural(n, *what), accept=lambda a, n=n: a.get("number") == n)


# 9 ---------------------------------------------------------------------------
@register
class JogadorMarca(Template):
    key = "jogador_marca"
    name = "[Jogador] marcará na rodada?"
    answer_type = "yes_no"
    scope = "match"
    category = "gols"

    def variants(self, ctx, rng):
        out = []
        for s in ctx.top_scorers:
            m = ctx.team_match(s.team_id)
            if m is None:
                continue
            out.append(self.draft(
                ctx, f"{s.name} ({s.team_name}) marcará na rodada?", options=YES_NO, match_ids=[m.id],
                params={"player_id": s.player_id, "player_name": s.name, "team_id": s.team_id, "match_id": m.id},
                variant=str(s.player_id),
                rule=f"Vale gol no jogo {m.label} (gol de pênalti conta, gol contra não). Se o jogo for adiado, "
                     "a pergunta fica pendente e os pontos entram na rodada mais próxima da data em que o jogo "
                     "for disputado."))
            if len(out) == 4:
                break
        return out

    def solve(self, q, facts, config):
        m, pending = _match_or_defer(facts, q.params["match_id"])
        if pending:
            return pending
        n = m.player_goals()[q.params["player_id"]]
        return _yes_no(n >= 1, _plural(n, "gol", "gols"))


# 10 --------------------------------------------------------------------------
@register
class HatTrick(Template):
    key = "hat_trick"
    name = "Hat-trick / dois gols no mesmo jogo"
    answer_type = "yes_no"
    category = "gols"

    def variants(self, ctx, rng):
        r = "Gols do mesmo jogador no mesmo jogo (gol contra não conta; pênalti conta)." + ADIADOS
        return [
            self.draft(ctx, "Algum jogador fará hat-trick (3 gols ou mais no mesmo jogo)?", options=YES_NO,
                       params={"min": 3}, rule=r, variant="3"),
            self.draft(ctx, "Algum jogador fará pelo menos dois gols no mesmo jogo?", options=YES_NO,
                       params={"min": 2}, rule=r, variant="2"),
        ]

    def solve(self, q, facts, config):
        best = facts.max_player_goals_in_a_match()
        return _yes_no(best >= q.params["min"], f"máximo de um jogador num jogo: {_plural(best, 'gol', 'gols')}")


# 11 --------------------------------------------------------------------------
@register
class JogoMaisCartoes(Template):
    key = "jogo_mais_amarelos"
    name = "Jogo com mais cartões amarelos / mais gols"
    answer_type = "choice"
    category = "cartoes"
    default_points = 15

    def variants(self, ctx, rng):
        opts = [{"value": str(m.id), "label": m.label} for m in sorted(ctx.matches, key=lambda m: m.label)]
        return [
            self.draft(ctx, "Qual jogo terá mais cartões amarelos?", options=opts, params={"metric": "yellow"},
                       variant="yellow",
                       rule="Conta amarelo simples e segundo amarelo. Empate no topo: vale qualquer um dos "
                            "empatados." + ADIADOS),
            self.draft(ctx, "Qual jogo terá mais gols?", options=opts, params={"metric": "goals"},
                       variant="goals", category="gols",
                       rule="Placar oficial. Empate no topo: vale qualquer um dos empatados." + ADIADOS),
        ]

    def solve(self, q, facts, config):
        from app.domain.facts import YELLOW_KINDS
        valid = {int(o["value"]) for o in q.options}
        played = [m for m in facts.played if m.id in valid]
        if not played:
            return Solution("void", reason="nenhum jogo disputado")
        metric = (lambda m: m.count(YELLOW_KINDS)) if q.params["metric"] == "yellow" else (lambda m: m.total_goals)
        top = max(metric(m) for m in played)
        if top == 0:
            return Solution("void", reason="nenhum jogo teve o evento")
        ids = [m.id for m in played if metric(m) == top]
        unit = ("cartão amarelo", "cartões amarelos") if q.params["metric"] == "yellow" else ("gol", "gols")
        names = ", ".join(facts.match(i).label for i in ids)
        return Solution("ok", {"choices": [str(i) for i in ids]}, f"{names} ({_plural(top, *unit)})",
                        accept=lambda a, s={str(i) for i in ids}: a.get("choice") in s)


# 12 --------------------------------------------------------------------------
RESULT_OPTS = [{"value": "vitoria", "label": "Sim, vence"}, {"value": "derrota", "label": "Não, perde"},
               {"value": "empate", "label": "Empata"}]


@register
class LiderVence(Template):
    key = "lider_vence"
    name = "O líder (ou o lanterna) vencerá seu jogo?"
    answer_type = "choice"
    scope = "match"
    category = "resultado"

    def variants(self, ctx, rng):
        out = []
        for label, idx in (("líder", 0), ("lanterna", -1), ("vice-líder", 1)):
            if not ctx.standings or len(ctx.standings) <= abs(idx):
                continue
            team = ctx.standings[idx]
            m = ctx.team_match(team)
            if m is None:
                continue
            name = ctx.team_names.get(team, "?")
            out.append(self.draft(
                ctx, f"O {label} ({name}) vencerá seu jogo?", options=RESULT_OPTS, match_ids=[m.id], variant=label,
                params={"team_id": team, "team_name": name, "match_id": m.id,
                        "side": "home" if m.home_team_id == team else "away"},
                rule=f"{name} é o {label} na classificação no momento da publicação. Vale o resultado oficial de "
                     f"{m.label}. Se o jogo for adiado, a pergunta fica pendente e os pontos entram na rodada mais "
                     "próxima da data em que o jogo for disputado."))
        return out

    def solve(self, q, facts, config):
        m, pending = _match_or_defer(facts, q.params["match_id"])
        if pending:
            return pending
        r = m.result
        v = "empate" if r == "draw" else ("vitoria" if r == q.params["side"] else "derrota")
        label = next(o["label"] for o in RESULT_OPTS if o["value"] == v)
        return Solution("ok", {"choice": v}, f"{label} ({m.home_name} {m.home_score} x {m.away_score} {m.away_name})",
                        accept=lambda a, v=v: a.get("choice") == v)


ALL_KEYS = ["artilheiro_rodada", "expulsoes", "total_gols", "placar_exato", "zero_a_zero", "time_mais_gols",
            "gol_penalti", "mandantes_vencem", "jogador_marca", "hat_trick", "jogo_mais_amarelos", "lider_vence"]

