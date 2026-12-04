from __future__ import annotations

import os
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import comb
from urllib.parse import parse_qs


HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
MAX_DICE = 20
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


def disarm_damage_probabilities(
    dice: int, success_floor: int = 4
) -> list[tuple[int, float]]:
    success_faces = 11 - success_floor
    return binomial_tail_probabilities(
        dice,
        success_outcomes=success_faces**2,
        total_outcomes=100,
    )


def crit_probabilities(dice: int) -> list[tuple[int, float]]:
    return binomial_tail_probabilities(dice, success_outcomes=2, total_outcomes=10)


def damage_probabilities(
    dice: int, crit_effect: str = "none", success_floor: int = 4
) -> list[tuple[int, float]]:
    if crit_effect not in CRIT_EFFECTS:
        raise ValueError(f"Unknown crit effect: {crit_effect}")
    if not 1 <= success_floor <= 10:
        raise ValueError("The 'hits on' must be between 1 and 10.")

    success_faces = 11 - success_floor
    failure_faces = 10 - success_faces
    crit_faces = 11 - max(9, success_floor)
    regular_success_faces = success_faces - crit_faces

    if crit_effect == "damage_per_crit":
        states: list[dict[int, int]] = [dict() for _ in range(5)]
        states[0][0] = 1
        for _ in range(dice):
            next_states: list[dict[int, int]] = [dict() for _ in range(5)]
            for crits, damage_counts in enumerate(states):
                for damage, outcomes in damage_counts.items():
                    if failure_faces:
                        next_states[crits][damage] = (
                            next_states[crits].get(damage, 0)
                            + outcomes * failure_faces
                        )
                    if regular_success_faces:
                        next_states[crits][damage + 1] = (
                            next_states[crits].get(damage + 1, 0)
                            + outcomes * regular_success_faces
                        )
                    if crit_faces:
                        next_crits = min(crits + 1, 4)
                        crit_damage = damage + 1 + (crits < 4)
                        next_states[next_crits][crit_damage] = (
                            next_states[next_crits].get(crit_damage, 0)
                            + outcomes * crit_faces
                        )
            states = next_states

        damage_counts: dict[int, int] = {}
        for state in states:
            for damage, outcomes in state.items():
                damage_counts[damage] = damage_counts.get(damage, 0) + outcomes
        denominator = 10**dice
    elif crit_effect == "none":
        damage_counts = {
            hits: comb(dice, hits)
            * success_faces**hits
            * failure_faces ** (dice - hits)
            for hits in range(1, dice + 1)
        }
        denominator = 10**dice
    else:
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
                * success_faces**hits
                * failure_faces ** (dice - hits)
            )
            no_crit_outcomes = (
                comb(dice, hits)
                * regular_success_faces**hits
                * failure_faces ** (dice - hits)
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
        denominator = 10**dice * (100 if bonus_dice else 1)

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
    disarm: bool = False,
    crit_effect: str = "none",
    success_floor: int = 4,
    success_floor_value: str = "4",
) -> str:
    if disarm:
        crit_effect = "none"

    result = ""
    if error:
        result = f'<p class="error" role="alert">{escape(error)}</p>'
    elif dice is not None:
        probabilities = (
            disarm_damage_probabilities(dice, success_floor)
            if disarm
            else damage_probabilities(dice, crit_effect, success_floor)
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
        if disarm:
            crit_rows = ""
            result += (
                f'<p class="summary">A die must roll {success_floor} or higher '
                "before it is rerolled; the reroll must also meet the floor.</p>"
            )
        else:
            crit_rows = "".join(
                f"<tr><th scope=\"row\">{crits} or more</th>"
                f"<td>{format_percentage(probability)}</td></tr>"
                for crits, probability in crit_probabilities(dice)
            )
            result += (
                ""
            )
        result += (
            '<h3>Damage probabilities</h3>'
            '<table><thead><tr><th scope="col">Damage</th>'
            '<th scope="col">Probability</th></tr></thead>'
            f"<tbody>{rows}</tbody></table>"
        )
        if not disarm:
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
  <title>10-sided Dice Probability</title>
  <style>
    :root {{ color-scheme: light dark; font-family: system-ui, sans-serif; }}
    body {{ max-width: 42rem; margin: 3rem auto; padding: 0 1rem; line-height: 1.5; }}
    h1 {{ line-height: 1.15; }}
    form {{ display: flex; flex-wrap: wrap; align-items: end; gap: .75rem; margin: 1.5rem 0; }}
    label {{ display: grid; gap: .35rem; }}
    input, button {{ font: inherit; padding: .55rem .7rem; }}
    input {{ width: 9rem; }}
    input[type="checkbox"] {{ width: auto; }}
    .checkbox-label {{ display: flex; align-items: center; gap: .5rem; }}
    fieldset {{ border: 1px solid GrayText; padding: .5rem .75rem; }}
    fieldset label {{ display: grid; gap: .35rem; }}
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
      <label class="checkbox-label" for="disarm">
        <input id="disarm" name="disarm" type="checkbox"{' checked' if disarm else ''}>
        Disarm (reroll successes once)
      </label>
      <fieldset id="crit-effect-group"{' disabled' if disarm else ''}>
        <legend>Crit effect</legend>
        <label for="crit-effect">
          Effect
          <select id="crit-effect" name="crit_effect">
            {''.join(f'<option value="{key}"{" selected" if key == crit_effect else ""}>{escape(label)}</option>' for key, label in CRIT_EFFECTS.items())}
          </select>
        </label>
      </fieldset>
      <br/>
      <button type="submit">Calculate</button>
    </form>
    {result}
  </main>
  <script>
    const disarmCheckbox = document.getElementById("disarm");
    const critEffectGroup = document.getElementById("crit-effect-group");
    const critEffectSelect = document.getElementById("crit-effect");
    disarmCheckbox.addEventListener("change", () => {{
      critEffectGroup.disabled = disarmCheckbox.checked;
      if (disarmCheckbox.checked) {{
        critEffectSelect.value = "none";
      }}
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

        disarm = False
        crit_effect = "none"
        dice_value = ""
        success_floor_value = "4"
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 1024:
                raise ValueError
            body = self.rfile.read(length).decode("utf-8")
            fields = parse_qs(body, strict_parsing=True)
            disarm = "disarm" in fields
            dice_value = fields["dice"][0]
            crit_effect = fields.get("crit_effect", ["none"])[0]
            success_floor_value = fields["success_floor"][0]
            if crit_effect not in CRIT_EFFECTS:
                raise ValueError
            dice = int(dice_value)
            success_floor = int(success_floor_value)
            if not 1 <= dice <= MAX_DICE:
                raise ValueError
            if not 1 <= success_floor <= 10:
                raise ValueError
        except (KeyError, UnicodeDecodeError, ValueError):
            self._send_html(
                render_page(
                    dice_value=dice_value,
                    success_floor_value=success_floor_value,
                    error=(
                        f"Enter 1 to {MAX_DICE} dice and a success floor from 1 to 10."
                    ),
                    disarm=disarm,
                    crit_effect=crit_effect,
                ),
                status=400,
            )
            return

        self._send_html(
            render_page(
                dice_value=str(dice),
                dice=dice,
                disarm=disarm,
                crit_effect=crit_effect,
                success_floor=success_floor,
                success_floor_value=str(success_floor),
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
