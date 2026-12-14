# Drunken Goddess Reflux • Forced finishes

These plays use the shelf, your cards and public reveals. They assume ordinary scoring, the listed cards are playable at the level shown, and no extra effects change the meters or choices. A **forced finish** means every legal outcome of the play wins this turn under those conditions. A guarantee for every match is impossible from arbitrary positions. For example, once locked in at 19/20 against 0/20 with three 1s and no playable cards or modifiers, every choice loses.

**Room** is your limit minus your current meter. **Need** is Femme's limit minus her meter. A gain equal to your room busts you. A gain equal to her need usually wins. Never count a simultaneous bust as a win.

## Best surprise play

You have **17/20**. Femme has **13/20**. The shelf was **1, 5, 5**. You hold level 1 Demon's Blessing and Pukey Kiss. You need no Check.

1. Bless any hidden glass. Blessing doubles it and calls the same reveal routine as Check.
2. If it shows **10**, play Kiss and take the **10**. Femme gains 10 plus either 1 or 5.
3. If it shows **2**, the other two must be 5s. Play Kiss and take **either 5**. Femme gains 5 plus either 2 or 5.

Your gain is zero. Her minimum is **7**, just enough. The coach now finds this forced win. Kiss alone wins just one time in three. If you also have Check, use it first to identify a 5. Bless that 5 and take it with Kiss for at least **11**.

## How to force overkill

Add **10** to the ordinary need. For example, against 15/20 the overkill target is 30, so the required gain is 15. In the table below, any play with a minimum gain of 15 or more qualifies if you survive. Bless a known 9 and leave it with Double-Fist for 18. With a known 5 and two Blessings, two ×2s make 20. The coach favors the highest overkill odds among forced wins. It also evaluates the danger of a short hit under Last Call.

## What to lock in

The table gives the minimum room you need and the largest need you can cover. Use the card's **current playable level**. Double-Fist always budgets the full cost. Blessing is ×2 unless specified. “Known” includes deduction.

| Shelf | Play | Min room | Max need |
|---|---|---:|---:|
| 1, 1, 5 | Locate the 5. Double-Fist the two 1s. | 3 | 5 |
| 1, 1, 5 | Bless the 5 first, then take the two 1s. | 3 | 10 |
| 1, 1, 9 | Bless the 9 first, then take the two 1s. | 3 | 18 |
| 1, 5, 5 | Check once. Drink a revealed 1. On a 5, Double-Fist the other two. | 7 | 5 |
| 1, 5, 5 | No Check? Bless blind. Drink a 2. On a 10, Double-Fist the other two. | 7 | 5 |
| 1, 5, 5 | Check once. Bless a known 5, then Double-Fist the other two. | 7 | 10 |
| 1, 5, 5 | Breakthrough on the known 1. Femme must take a 5. | 1 | 5 |
| 1, 5, 5 | Bell MAX, then take the known 1. | 2 | 10 |
| 1, 5, 5 | Bless one 5, Bell MAX, then take the known 1. | 2 | 15 |
| 1, 5, 5 | Kiss any glass without checking. | 1 | 6 |
| 1, 5, 5 | Blind Bless, then Kiss as above. | 1 | 7 |
| 1, 5, 5 | Check once, Bless a 5, Kiss that same glass. | 1 | 11 |
| 5, 5, 5 | Breakthrough on any glass. | 1 | 5 |
| 5, 5, 5 | Kiss any glass. | 1 | 10 |

Kiss normally unlocks within four points of your limit. Its first level already transfers your positive gain. Higher levels improve the next hand. On 1, 5, 5 a single Check always locates **a 5**. Finding the lone 1 can take two Checks. On 1, 1, 5 the reverse applies. Never assume a bonus reveal.

## Mechanics worth exploiting

- **Stack the multiplier.** The Blessing ability reads the existing multiplier, multiplies it, then writes it back. If a second copy can target the same glass, two ×2s turn 5 into **20**. Two ×5s reach **99**, the per-glass cap. Confirm the displayed number before committing. Duplicate targeting has not been tested live.
- **Bless Water for recovery.** With plain Water and no interfering effects, ×2 turns −3 into **−6**. On −3, 5, 5 take that Water and leave two 5s. Your meter stops at zero. Unlike Cool Off, this costs no maximum. Heaven or Hell resets the glass multiplier to 1 when replacing its drink, so flip **before** Blessing.
- **Time Heaven or Hell.** The normal widget reads the animation counter. Front maps to Water at counter values 0–5 and 15 or higher. The middle, 6–14, gives Hellspirytus. Aim near the start of a cycle for Water or near the middle for +9. The animation has 18 frames. Input delay and the counter update can shift what you see. A missing animation uses a random fallback. No exact click timing is guaranteed.
- **Make Sudden Death work for you.** If the actual shelf shows three 5s and you have Breakthrough or Kiss, the forced finishes above work even with one point of room. Verify the values and other active rules first.
- **Use the reversed scoring rule.** When Femme's drinks reduce her meter, the inversion code turns a negative drink into a positive gain. If Water is present, leaving it for her with Double-Fist can finish the round. Budget both drinks you take. Do not apply ordinary Kiss math under inversion.
- **Avoid the Overkill trap.** Under Overkill Only, reaching the limit through nine over can reset Femme to six below it. Aim for the limit plus 10 in a single hit. Kiss and her own drink can resolve separately, so adding them on paper can mislead you.
- **Do not rely on a favorite slot.** The shuffle swaps drink assignments. The ordinary selection ability filters out selected glasses and calls a random array choice. A native center-preference routine exists, but I found no call to it in that ability.

## What the coach models

The search includes blind Blessing, repeated Blessings and boosted Water. Successful Double-Fist halving truncates a positive total, so 7 becomes **3**. For ordinary positive glasses, Liver reductions stop at zero **per glass**. A level 4 Liver on a 1 and a 5 gives 0 + 1. Passive reductions also weaken a Kiss. The coin forecast still treats timing as a 50/50 guess. The coach uses the worse of both Kiss resolution orders under Last Call.

## Verification and limits

I inspected the Steam Win64 shipping build with SHA-256 `aae6cb98ba6a8cc109ca9708174995a997b34c9e2d7ad2c29d2068f2975ae1b7` and its cooked Blueprint data. These are static findings. I did not play a live match or modify the game. No hidden glass reads are needed.

Run `python3 -B verify_finishers.py` to enumerate the normal-rule examples. The script checks worst cases over distinct layouts and all remaining choices, with no favorable random bonus. It checks the arithmetic independently of the coach. It does not emulate the interface, prove card availability or test timing.

| Evidence in this build | What it supports |
|---|---|
| `GA_SkillEffect_SelectGlass_MultiplyAlcohol` at export-file offsets `0x2498`, `0x24ed`, `0x2574` | Multiplication, multiplier write and OpenToPlayer |
| `GA_Fam_SelectGlass` at `0x13e5`, native `0x144dc6f90` | Random selection and shuffle |
| `0x144da9ee0`, `0x144da9ca0`, `BP_DrinkResultEffect_MultiplyAlco` | Per-glass cap, additive effects and truncation after summing |
| `0x144dabf80`, `0x144dac070`, `0x144dabd10` | Kiss stores the positive amount, gives the player zero and transfers to Femme |
| `0x144dac1a0`, `0x144dd6c10` | Inversion and Overkill Only |
| `WB_CoinFlip.IsCurrentFront?`, `WB_PaperFlipbook`, `GA_SkillEffect_SelectGlass_ChangeDrinkByCoinflip` | Counter windows, drink mapping and multiplier reset |
