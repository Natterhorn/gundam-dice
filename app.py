from __future__ import annotations

import os
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import comb
from urllib.parse import parse_qs


HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
MAX_DICE = 20
MAX_REROLLS = 10
CRIT_EFFECTS = {
    "none": "N/A",
    "extra_dice": "Roll 2 additional dice",
    "damage_1": "+1 damage",
    "damage_2": "+2 damage",
    "damage_3": "+3 damage",
    "damage_4": "+4 damage",
    "damage_per_crit": "+1 damage for each crit (max 4)",
}


def binomial_tail_probabilities(
    dice: int, success_outcomes: int, total_outcomes: int
) -> list[tuple[int, float]]:
    failure_outcomes = total_outcomes - success_outcomes
    denominator = total_outcomes**dice
    tails = [0] * (dice + 1)
    running_outcomes = 0

    for successes in range(dice, 0, -1):
        running_outcomes += (
            comb(dice, successes)
            * success_outcomes**successes
            * failure_outcomes ** (dice - successes)
        )
        tails[successes] = running_outcomes

    return [
        (successes, tails[successes] / denominator)
        for successes in range(1, dice + 1)
    ]


def die_outcome_counts(
    success_floor: int, rerolls: int
) -> tuple[int, int, int, int]:
    if not 1 <= success_floor <= 10:
        raise ValueError("The 'hits on' must be between 1 and 10.")
    if not 0 <= rerolls <= MAX_REROLLS:
        raise ValueError(f"Rerolls must be between 0 and {MAX_REROLLS}.")

    success_faces = 11 - success_floor
    failure_faces = 10 - success_faces
    crit_faces = 11 - max(9, success_floor)
    regular_success_faces = success_faces - crit_faces
    attempts = rerolls + 1
    denominator = 10**attempts

    def outcomes_for(faces: int) -> int:
        return sum(
            failure_faces**misses
            * faces
            * 10 ** (rerolls - misses)
            for misses in range(attempts)
        )

    return (
        failure_faces**attempts,
        outcomes_for(regular_success_faces),
        outcomes_for(crit_faces),
        denominator,
    )


def disarm_outcome_counts(
    success_floor: int, rerolls: int = 0
) -> tuple[int, int, int, int]:
    failure_outcomes, regular_outcomes, crit_outcomes, initial_total = (
        die_outcome_counts(success_floor, rerolls)
    )
    reroll_failure, reroll_regular, reroll_crit, reroll_total = (
        die_outcome_counts(success_floor, 0)
    )
    hit_outcomes = regular_outcomes + crit_outcomes

    return (
        failure_outcomes * reroll_total + hit_outcomes * reroll_failure,
        hit_outcomes * reroll_regular,
        hit_outcomes * reroll_crit,
        initial_total * reroll_total,
    )


def crit_probabilities(
    dice: int,
    rerolls: int = 0,
    success_floor: int = 4,
    disarm: bool = False,
) -> list[tuple[int, float]]:
    if disarm:
        _, _, crit_outcomes, total_outcomes = disarm_outcome_counts(
            success_floor, rerolls
        )
    else:
        _, _, crit_outcomes, total_outcomes = die_outcome_counts(
            success_floor, rerolls
        )
    return binomial_tail_probabilities(
        dice, success_outcomes=crit_outcomes, total_outcomes=total_outcomes
    )


def damage_probabilities(
    dice: int,
    crit_effect: str = "none",
    success_floor: int = 4,
    rerolls: int = 0,
    disarm: bool = False,
) -> list[tuple[int, float]]:
    if crit_effect not in CRIT_EFFECTS:
        raise ValueError(f"Unknown crit effect: {crit_effect}")
    if disarm:
        failure_outcomes, regular_success_outcomes, crit_outcomes, total_outcomes = (
            disarm_outcome_counts(success_floor, rerolls)
        )
        success_outcomes = regular_success_outcomes + crit_outcomes
        damage_counts = {
            hits: comb(dice, hits)
            * success_outcomes**hits
            * failure_outcomes ** (dice - hits)
            for hits in range(1, dice + 1)
        }
        denominator = total_outcomes**dice
    else:
        failure_outcomes, regular_success_outcomes, crit_outcomes, total_outcomes = (
            die_outcome_counts(success_floor, rerolls)
        )
        success_outcomes = regular_success_outcomes + crit_outcomes

    if not disarm and crit_effect == "damage_per_crit":
        states: list[dict[int, int]] = [dict() for _ in range(5)]
        states[0][0] = 1
        for _ in range(dice):
            next_states: list[dict[int, int]] = [dict() for _ in range(5)]
            for crits, damage_counts in enumerate(states):
                for damage, outcomes in damage_counts.items():
                    if failure_outcomes:
                        next_states[crits][damage] = (
                            next_states[crits].get(damage, 0)
                            + outcomes * failure_outcomes
                        )
                    if regular_success_outcomes:
                        next_states[crits][damage + 1] = (
                            next_states[crits].get(damage + 1, 0)
                            + outcomes * regular_success_outcomes
                        )
                    if crit_outcomes:
                        next_crits = min(crits + 1, 4)
                        crit_damage = damage + 1 + (crits < 4)
                        next_states[next_crits][crit_damage] = (
                            next_states[next_crits].get(crit_damage, 0)
                            + outcomes * crit_outcomes
                        )
            states = next_states

        damage_counts: dict[int, int] = {}
        for state in states:
            for damage, outcomes in state.items():
                damage_counts[damage] = damage_counts.get(damage, 0) + outcomes
        denominator = total_outcomes**dice
    elif not disarm and crit_effect == "none":
        damage_counts = {
            hits: comb(dice, hits)
            * success_outcomes**hits
            * failure_outcomes ** (dice - hits)
            for hits in range(1, dice + 1)
        }
        denominator = total_outcomes**dice
    elif not disarm:
        bonus_dice = crit_effect == "extra_dice"
        bonus_damage = {
            "damage_1": 1,
            "damage_2": 2,
            "damage_3": 3,
            "damage_4": 4,
        }.get(crit_effect, 0)
        damage_counts = {}
        for hits in range(dice + 1):
            all_hit_outcomes = (
                comb(dice, hits)
                * success_outcomes**hits
                * failure_outcomes ** (dice - hits)
            )
            no_crit_outcomes = (
                comb(dice, hits)
                * regular_success_outcomes**hits
                * failure_outcomes ** (dice - hits)
            )
            crit_outcomes = all_hit_outcomes - no_crit_outcomes

            if bonus_dice:
                damage_counts[hits] = (
                    damage_counts.get(hits, 0) + no_crit_outcomes * 100
                )
                for extra_damage, extra_outcomes in enumerate((9, 42, 49)):
                    total_damage = hits + extra_damage
                    damage_counts[total_damage] = (
                        damage_counts.get(total_damage, 0)
                        + crit_outcomes * extra_outcomes
                    )
            else:
                damage_counts[hits] = (
                    damage_counts.get(hits, 0) + no_crit_outcomes
                )
                total_damage = hits + bonus_damage
                damage_counts[total_damage] = (
                    damage_counts.get(total_damage, 0) + crit_outcomes
                )
        denominator = total_outcomes**dice * (100 if bonus_dice else 1)

    max_damage = max(damage_counts)
    running_outcomes = 0
    thresholds = [0] * (max_damage + 1)
    for damage in range(max_damage, 0, -1):
        running_outcomes += damage_counts.get(damage, 0)
        thresholds[damage] = running_outcomes

    return [
        (damage, thresholds[damage] / denominator)
        for damage in range(1, max_damage + 1)
    ]


def format_percentage(probability: float) -> str:
    percentage = probability * 100
    return f"{percentage:.2f}%"


def render_page(
    dice_value: str = "",
    error: str = "",
    dice: int | None = None,
    crit_effect: str = "none",
    success_floor: int = 4,
    success_floor_value: str = "4",
    rerolls: int = 0,
    rerolls_value: str = "0",
    disarm: bool = False,
) -> str:
    result = ""
    if error:
        result = f'<p class="error" role="alert">{escape(error)}</p>'
    elif dice is not None:
        probabilities = damage_probabilities(
            dice, crit_effect, success_floor, rerolls, disarm
        )
        rows = "".join(
            f"<tr><th scope=\"row\">{damage} or more</th>"
            f"<td>{format_percentage(probability)}</td></tr>"
            for damage, probability in probabilities
        )
        result = (
            '<section class="results" aria-labelledby="results-heading">'
            f"<h2 id=\"results-heading\">Results for {dice} "
            f"{'die' if dice == 1 else 'dice'}</h2>"
        )
        if rerolls:
            result += (
                f'<p class="summary">A miss can be rerolled up to {rerolls} '
                f"{'time' if rerolls == 1 else 'times'}, stopping on the first "
                "success.</p>"
            )
        if disarm:
            result += (
                '<p class="summary">Disarm rerolls all Hits once, and '
                "all Crit effects are disabled.</p>"
            )
        result += (
            '<h3>Damage probabilities</h3>'
            '<table><thead><tr><th scope="col">Damage</th>'
            '<th scope="col">Probability</th></tr></thead>'
            f"<tbody>{rows}</tbody></table>"
        )
        if not disarm:
            crit_rows = "".join(
                f"<tr><th scope=\"row\">{crits} or more</th>"
                f"<td>{format_percentage(probability)}</td></tr>"
                for crits, probability in crit_probabilities(
                    dice, rerolls, success_floor
                )
            )
            result += (
                '<h3>Critical success probabilities</h3>'
                '<table><thead><tr><th scope="col">Critical successes</th>'
                '<th scope="col">Probability</th></tr></thead>'
                f"<tbody>{crit_rows}</tbody></table>"
            )
        result += "</section>"

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Gundam Assemble Dice Probability</title>
  <style>
    :root {{ color-scheme: light dark; font-family: system-ui, sans-serif; }}
    body {{ max-width: 42rem; margin: 3rem auto; padding: 0 1rem; line-height: 1.5; }}
    h1 {{ line-height: 1.15; }}
    form {{ display: flex; flex-wrap: wrap; align-items: end; gap: .75rem; margin: 1.5rem 0; }}
    label {{ display: grid; gap: .35rem; }}
    input, button {{ font: inherit; padding: .55rem .7rem; }}
    input {{ width: 9rem; }}
    label.checkbox {{ display: flex; align-items: center; gap: .45rem; min-height: 2.35rem; }}
    label.checkbox input {{ width: 1.25rem; height: 1.25rem; padding: 0; margin: 0; }}
    select {{ font: inherit; padding: .4rem; }}
    button {{ cursor: pointer; }}
    .hint, .summary {{ color: GrayText; }}
    .error {{ color: #c33; font-weight: 600; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 1rem; }}
    th, td {{ border-bottom: 1px solid GrayText; padding: .55rem; text-align: left; }}
    thead th:last-child {{ text-align: right; }}
    td {{ text-align: right; font-variant-numeric: tabular-nums; }}
  </style>
</head>
<body>
  <main>
    <h1>Gundam Assemble Dice Probability</h1>
    <form method="post">
      <label for="dice">Number of dice
        <input id="dice" name="dice" type="number" min="1" max="{MAX_DICE}"
               step="1" required value="{escape(dice_value, quote=True)}">
      </label>
      <label for="success-floor">Hits On
        <input id="success-floor" name="success_floor" type="number" min="1"
               max="10" step="1" required
               value="{escape(success_floor_value, quote=True)}">
      </label>
      <label for="rerolls">Rerolls
        <input id="rerolls" name="rerolls" type="number" min="0"
               max="{MAX_REROLLS}" step="1" required
               value="{escape(rerolls_value, quote=True)}">
      </label>
      <label for="crit-effect">
        Crit Effect
        <select id="crit-effect" name="crit_effect"{" disabled" if disarm else ""}>
          {''.join(f'<option value="{key}"{" selected" if key == crit_effect else ""}>{escape(label)}</option>' for key, label in CRIT_EFFECTS.items())}
        </select>
      </label>
      <label class="checkbox" for="disarm">
        <input id="disarm" name="disarm" type="checkbox" value="1"{" checked" if disarm else ""}>
        Disarm
      </label>
      <br/>
      <button type="submit">Calculate</button>
    </form>
    {result}
  </main>
  <script>
    const disarm = document.querySelector("#disarm");
    const critEffect = document.querySelector("#crit-effect");
    disarm.addEventListener("change", () => {{
      critEffect.disabled = disarm.checked;
    }});
  </script>
</body>
</html>"""


class DiceProbabilityHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/":
            self.send_error(404)
            return
        self._send_html(render_page())

    def do_POST(self) -> None:
        if self.path != "/":
            self.send_error(404)
            return

        crit_effect = "none"
        dice_value = ""
        success_floor_value = "4"
        rerolls_value = "0"
        disarm = False
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 1024:
                raise ValueError
            body = self.rfile.read(length).decode("utf-8")
            fields = parse_qs(body, strict_parsing=True)
            dice_value = fields["dice"][0]
            crit_effect = fields.get("crit_effect", ["none"])[0]
            success_floor_value = fields["success_floor"][0]
            rerolls_value = fields.get("rerolls", ["0"])[0]
            disarm = "disarm" in fields
            if crit_effect not in CRIT_EFFECTS:
                raise ValueError
            dice = int(dice_value)
            success_floor = int(success_floor_value)
            rerolls = int(rerolls_value)
            if not 1 <= dice <= MAX_DICE:
                raise ValueError
            if not 1 <= success_floor <= 10:
                raise ValueError
            if not 0 <= rerolls <= MAX_REROLLS:
                raise ValueError
        except (KeyError, UnicodeDecodeError, ValueError):
            self._send_html(
                render_page(
                    dice_value=dice_value,
                    success_floor_value=success_floor_value,
                    rerolls_value=rerolls_value,
                    error=(
                        f"Enter 1 to {MAX_DICE} dice, a success floor from 1 to 10, "
                        f"and 0 to {MAX_REROLLS} rerolls."
                    ),
                    crit_effect=crit_effect,
                    disarm=disarm,
                ),
                status=400,
            )
            return

        self._send_html(
            render_page(
                dice_value=str(dice),
                dice=dice,
                crit_effect=crit_effect,
                success_floor=success_floor,
                success_floor_value=str(success_floor),
                rerolls=rerolls,
                rerolls_value=str(rerolls),
                disarm=disarm,
            )
        )

    def _send_html(self, content: str, status: int = 200) -> None:
        encoded = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


if __name__ == "__main__":
    print(f"Dice probability app running at http://{HOST}:{PORT}")
    HTTPServer((HOST, PORT), DiceProbabilityHandler).serve_forever()
