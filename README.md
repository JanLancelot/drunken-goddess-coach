# Shot Coach

Double-click **Shot Coach.cmd** from Windows Explorer to start the panel. On this PC it uses Windows Python 3.13 at `C:\Python313`, Tk and pywin32. Start the game or return to its window. The panel hides while another app has focus. If exclusive fullscreen obscures the panel, use borderless mode.

- Drag the title bar to move the panel. **Fold** keeps the recommendation, bottles or glasses, odds and any Change price. **×** exits.
- During **Rule Choice**, **Accept** keeps Femme’s proposal and **Change** pays for a new rule. The coach flags risks to your current hand and meters and checks affordability. This is a rule-of-thumb recommendation. The next rule is unknown, and the coach does not estimate the odds of getting a better one.
- **Lock In** means keep the bottles. **Change** means reroll once, then check the new advice. The panel reads the Change price and your balance directly from the game. It never clicks or spends coins.
- **Keep** shows the odds with the current bottles. **Roll est.** averages the odds after one Change, with the best modeled play for each possible standard set. When both lines show 0% wins and busts, compare the average meter gains. Lower is better for you and higher is better for Femme.
- After the shuffle, **?** means unknown. **\*** means a value can be deduced from the bottle pool and the other reveals. Left, Center and Right refer to the player's view. When several choices tie, the coach may name just one.
- Follow one step at a time. Wait for the advice to update after Check or any other change. A card number is its estimated usable level. The panel may briefly pause while shots are moving, a selection is resolving, or you are between turns.
- **If you cool first** shows your meter immediately after Cool Off, before the drink. Each affected card shows its change in power. **Back at** gives the meter needed to restore that power. **Unreachable** means you would hit your new limit before regaining the level. Follow the recommended order if it says to play a card first.
- **Win** counts outcomes where Femme reaches her limit and you stay below yours. **Overkill** is the share of all outcomes where you win with Femme at least 10 over her limit. It is included in Win. **Bust** includes simultaneous busts. Win and Bust can add up to less than 100% when the round can continue.
- **Overkill at 30 · Femme needs +15** means Femme is at 15/20 and must gain 15 this turn for an overkill. The target stays visible in Fold. Odds below 1% or above 99% are marked when rounding would hide an outcome.
- **5-turn est.** includes this turn and four simulated turns. If all simulated matches continue, the panel shows how far each player is projected to be from their limit. More room for you and less for Femme are favorable. The bottle forecast follows the recommended action.
- **Discard** shows the full set to drop and what to select or unselect next. **Confirm discard** appears when the selection matches. A full hand is playable. The panel switches to discard advice only when the game opens the prompt.

## Bold plays and overkill

The coach takes a forced win when one is available. Among forced wins it picks the best overkill odds, then the fewest expected steps. A sampled redraw cannot establish a forced win.

When the outcome is uncertain, the coach compares your room below your limit with the gain Femme needs to lose. The further behind you are, the more it values a fast finish. Overkill earns a bonus on winning outcomes, including in the forecasts used for discards.

**Bold play** shows what you gain over a lower-risk option. The expanded panel names the safer play and gives its odds. For example, at 17/20 against 14/20 with hidden 1, 1, 5 and playable level 1 Bell and level 2 Breakthrough, Bell gives a 33% immediate win chance and a 33% bust chance. Breakthrough has 0% for both. If Femme is at 12/20 instead, Bell cannot finish and the coach prefers Breakthrough.

The coach rejects added bust risk when it costs more than 10 percentage points of estimated five-turn win chance compared with a safer play. It also requires a gain in win chance plus 40% of the change in overkill chance, either now or across five turns. That gain must cover at least one tenth of the extra bust risk. These preferences are heuristics. The same comparison applies to a riskier Change.

For example, at 12/20 against 15/20 with a known 9 and two 1s, Double-Fist alone wins. With level 1 Blessing available, the panel recommends blessing the 9 first. Taking both 1s gives Femme 18 and finishes at 33/20. See [forced finishes](winning-lines.md) for more examples.

A blind Blessing opens a glass. In the expanded panel, **After reveal** lists the follow-up for each possible boosted number. Check the updated advice after each use. The coach can stack Blessings to the per-glass cap of 99 and boost Water for recovery. Confirm that the game allows the same target again before relying on a stack.

## Setting up a stronger hand

The coach can choose a stronger drink to unlock a card or raise its playable level for the next turn. The full and folded panels show a possible meter result and a useful upgrade. A suggested partner is a compatible card already in the projected hand. Check the panel again after reveals, draws and rule changes.

For example, at **23/32** against **22/30** with known glasses **1, 5, 5**, level 2 Check and Blessing, and a locked Pukey Kiss, the coach can choose a **5**. That takes you to **28/32**, unlocks Kiss and saves Blessing. On the next turn a blessed strong drink can give Femme both the transfer and her own drink. The next bottles and the result are uncertain.

For each surviving outcome, the coach replays the same next deal with one retained card capped at its old level. It measures the improvement in immediate finishes, overkills, survival and meter position. Only the most valuable upgrade on each outcome gets extra credit, capped at 18 score points. A spent or discarded card earns no credit. The displayed odds use the actual projected levels.

To change the recommendation, the setup must improve the estimated chance of a finish over two or five turns, counting overkill as 40% extra. It can give up at most 10 percentage points of five-turn win chance and five points of that combined rating. Forced wins and the usual bust-risk checks still take priority.

## Forecasts under special rules

**5-turn est. if Last Call stays** means the forecast keeps that rule active through the simulated turns. The game can change the rules before then. The coach updates its advice when a new rule appears. The same assumption applies to Decree, Femme’s Blessing and Brain Fog, including the four-turn discard forecast. Future bottle values still use the ordinary 1 and 5 model.

Under Last Call, the coach counts only wins at least 10 over Femme’s limit. A smaller hit that reaches the limit resets her meter to six below the limit, with a floor of zero. For example, from 17/20, five consecutive gains of 1 take her through 18, 19, 14, 15 and 16. With this rule active, the Win and Overkill percentages should match. The projected gap is to her ordinary limit. The overkill target is shown separately.

## Data boundary

The Windows adapter checks the game title and executable hash before using a read-only process handle to retrieve match data. It supports the local Steam and Downloads builds listed in `game_feed.py`. Only the Steam build has been tested live. An unrecognized update will display a warning.

The adapter sorts the displayed three-bottle pool, checks each glass's open-to-player flag before following its drink reference, and excludes sealed and face-down cards. The strategy module receives only the public board. It has no game connection. No screen capture, input automation, game injection, save changes, network calls or match history logging are used by the panel.

## How to interpret the advice

The engine enumerates all layouts consistent with public reveals. It compares ordinary drinks, up to two Checks and their bonus reveals, Cool Off, blind and repeated Blessings, Double-Fist, Bell, Breakthrough and Pukey Kiss. It models Femme's ordinary pick as random. An immediate win scores 120 to 155 points depending on the meter gap. Overkill adds 55. It also accounts for busts, progress toward both limits and the cards spent. The forced-win ranking above takes precedence over the score.

Each ongoing outcome carries both meters, the new limit and unspent cards into four simulated turns. The coach uses common sample deals for competing actions. It evaluates 80 paths when Cool Off is playable and 20 otherwise, reduced to six per replacement hand after Resetting Shot. Future plays use a simplified strategy. The score values combinations left in hand, extra draws, the cost of exceeding capacity and whether you can reach Femme’s limit before your own. It recalculates as each choice appears.

**Cool Off** trades a lower meter for a permanently lower limit. At 7/20, level 1 leaves you at 0/17, so you gain four points of room. Taking a known 1 without cooling leaves you at 8/20. If you have unlocked level 2, waiting until 14/20 lets you gain six points of room instead. The coach estimates the value of holding the card using the levels reachable before busting. For each possible drink it gives immediate credit for extra room needed to survive a standard 5 with current passive effects. The forecast checks for a safe drink before spending Cool Off and accounts for the reduced limit on later turns.

The coach scores each held card at its usable level. It gives partial credit for stronger effects you can reach later, with half credit for an upgrade four points away. An unreachable level adds no value. This also affects discard choices. Setup plays like Blessing or Doping can use their stronger effect before cooling. The final action uses the reduced meter and limit. The base thresholds and card descriptions in the local game give the following values.

| Card | Meter for levels 1 / 2 / 3 / MAX | Effect at those levels |
|---|---|---|
| Check | 1 / 13 / 25 / 37 | Extra reveal chance 0% / 30% / 60% / 90% |
| Double-Fist | 2 / 14 / 26 / 38 | Halving chance 0% / 10% / 25% / 50% |
| Cool Off | 2 / 14 / 26 / 38 | Relief 8 / 8 / 8 / 10, limit loss 3 / 2 / 1 / 1 |
| Blessing | 10 / 22 / 34 / 46 | ×2 / ×3 / ×4 / ×5 |
| Bell | 10 / 22 / 34 / 46 | Both glasses 50% / 70% / 90% / 100% |
| Breakthrough | 2 / 14 / 26 / 38 | No Check / 50% chance of one / one / two |
| Doping | 1 / 13 / 25 / 37 | Reduction per Liver 1 / 2 / 3 / 4 |
| Heaven or Hell | 2 / 14 / 26 / 38 | Coin speed 100% / 50% / 25% / 10% |
| Pukey Kiss | 4 / 3 / 2 / 1 points below limit | Checks left 0 / 1 / 2 / 3 |
| Resetting Shot | 2 / 14 / 26 / 38 | Bonus Check chance 0% / 25% / 50% / 100% |

The draw model uses unlocked normal draw weights and ranks, with a fallback of 70% Check, 20% Double-Fist and 10% Cool Off. It approximates one normal draw per glass, Liver rewards, Breakthrough bonus Checks and Pukey Kiss hand replacement. It reads the base hand limit and bonus. For each possible one- or two-card draw it estimates which cards to keep, then values the remaining hand. This accounts for freeing a slot before drawing. During an actual discard it compares distinct remaining hands over 48 four-turn scenarios each. Above 1,024 possible selections it removes cards one at a time using estimated hand value. Hidden or sealed cards are excluded. If there are too few visible cards the panel asks you to review the choices.

The following cards affect both the bottle decision and the glass advice. The search considers one use of each per evaluation and recalculates after each play.

- **Heaven or Hell** compares glass targets and plans a response to both Water (−3) and Hellspirytus (+9). Estimates assume a 50/50 flip. Upgrades reduce coin speed to 50%, 25% or 10%. The panel names the preferred result and gives a timing hint. An early stop favors Water and a mid-cycle stop favors Hellspirytus. Input delay and a random fallback can change the result. When a hidden glass is replaced, the coach keeps all possibilities for the discarded value. The original bottle list may no longer describe the three glasses.
- **Doping** earns one Demon’s Liver per glass you drink at the next draw. The coach estimates the value of that protection if the round continues. It gives no immediate protection against busting. Double-Fist can earn two Liver cards.
- **Resetting Shot** redraws the other visible active cards from the eligible pool and keeps passives. The bonus Check chances are 0%, 25%, 50% and 100% by level. The coach averages all replacement hands up to 55 distinct hands, then uses a repeatable sample of 40 draws for larger searches. When the initial redraw would need sampling, the coach only considers Resetting Shot as the first action and reevaluates after each play. If the pool is unavailable it skips uncertain replacements. Follow the updated advice once the new hand appears.

The reroll estimate uses the game's weights for zero through three strong bottles. The fallback weights are 5%, 45%, 45% and 5%. The model uses standard values of 1 and 5, adjusts for Double and Triple, and approximates Sudden Death and Armageddon. Special bottle substitutions and deck bonuses can change the actual result. The coach never reads the next roll.

The coach keeps a forced win unless every modeled reroll also wins and improves the overall chance of overkill. Ties favor keeping. If the price is unavailable, or a paid roll cannot be confirmed affordable, it recommends **Lock In** as a precaution. A paid Change needs a larger improvement as the price rises or the balance shrinks. This spending preference is a heuristic. The coach reassesses after each roll and does not budget for future turns.

Treat the odds as estimates. Double-Fist rolls once on the combined positive gain. A successful half rounds down, so 7 becomes 3. Liver reductions stop at zero on each ordinary glass. Kiss transfers only positive gain after passives. Under Last Call the coach tries both orders of the Kiss transfer and Femme’s own drink and uses the worse result, because a short hit can reset her meter. It assumes an ordinary pick on Bell failure. It estimates card availability from thresholds and unlocked ranks. The forecast assumes ordinary future bottles and approximates passive duration. It omits future rule changes, special draws, coin spending and some card interactions. A sampled 0% or 100% is no guarantee. Keep the panel running through a flip or Doping play so it can follow the visible changes. Check the game's displayed rules and playable cards before committing.

Run the test suite with `C:\Python313\python.exe -B -m unittest test_coach` from this folder. The tests use simulated positions and guard against reads of closed glasses and blocked cards.
