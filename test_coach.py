import itertools
import struct
import sys
import unittest
from unittest.mock import patch
from dataclasses import replace

from card_power import threshold
from evidence import Evidence
from forecast import (DEFAULT_DRAWS, DiscardChoice, advise_discard, cool_effect,
                      draw_reserve, forecast, reserve)
from strategy import (Board, RuleChoice, advise, advise_rule, evaluate_offer, layouts, level,
                      ranges, replace_glass, reset_hands, worth_risk)

if sys.platform == 'win32':
    from game_feed import Match, Waiting


class TestRuleForecast(unittest.TestCase):
    def test_triple_next_deal_reaches_exact_overkill(self):
        # Femme goes 22 -> 25 -> 40. We go 1 -> 4 -> 19.
        b = Board((1,40),(22,30),(3,3,3),rules=(2,),
                  patterns=((3,1),),draws=((1,1,1),))
        p = advise(b)[0]
        self.assertEqual((p.win,p.future_win,p.future_overkill,p.future_bust), (0,1,1,0))

    def test_armageddon_water_reduces_both_meters_on_future_deals(self):
        # After a 9 each and four -3s, the meters are 7 and 0.
        b = Board((10,30),(1,30),(9,9,9),rules=(11,),
                  patterns=((0,1),),draws=((1,1,1),))
        p = advise(b)[0]
        self.assertEqual((p.future_room,p.future_need), (23,30))

    def test_last_call_cannot_win_on_standard_drinks_alone(self):
        b = Board((1,20),(17,20),(1,1,1),rules=(14,))
        self.assertEqual(advise(b)[0].future_win, 0)

    def test_last_call_replays_reset_and_preserves_ordinary_scoring(self):
        b = Board((1,20),(17,20),(1,1,1),patterns=((0,1),),draws=((1,1,1),))
        self.assertEqual(advise(b)[0].future_win, 1)
        # 17 -> 18 -> 19 -> 14 (reset) -> 15 -> 16.
        p = advise(replace(b,rules=(14,)))[0]
        self.assertEqual((p.future_win,p.future_overkill,p.future_need), (0,0,4))

    def test_sudden_death_discard_keeps_breakthrough_to_survive(self):
        # Even the weakest pattern deals three 5s. Check cannot save us.
        d = DiscardChoice((17,20),(15,20),((1,1),(6,1)),1,rules=(8,),
                          patterns=((0,1),),draws=((1,1,1),))
        best, other = advise_discard(d)
        self.assertEqual((best.drop,best.wins,other.busts), (((1,1),),1,1))

    def test_breakthrough_leaves_a_tripled_drink_under_sudden_death(self):
        d = DiscardChoice((17,20),(15,20),((6,1),(6,1)),1,rules=(2,8),
                          patterns=((0,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].overkills,1)

    def test_last_call_discard_does_not_count_ordinary_wins(self):
        d = DiscardChoice((1,20),(17,20),((1,1),(1,1)),1,
                          patterns=((0,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].wins,1)
        self.assertEqual(advise_discard(replace(d,rules=(14,)))[0].wins,0)

    def test_last_call_requires_a_single_qualifying_hit_from_kiss(self):
        # After drinking 1, Kiss can transfer 10 alongside Femme's 5.
        # Either hit resets her before the other can reach 30.
        b = Board((15,20),(17,20),(1,1,1),cards=((4,1),(9,1)),rules=(14,),
                  patterns=((3,1),),draws=((1,1,1),))
        p = next(p for p in advise(b) if p.move == 'Drink Left')
        self.assertEqual((p.next_finish,p.future_win,p.future_overkill), (0,0,0))

    def test_last_call_accepts_exactly_ten_over_on_a_future_turn(self):
        # At 22/40, Blessing triples a known 5. Double-Fist leaves it for Femme.
        b = Board((21,40),(14,20),(1,1,1),cards=((4,2),(2,1)),rules=(14,),
                  patterns=((2,1),),draws=((1,1,1),))
        p = next(p for p in advise(b) if p.move == 'Drink Left')
        self.assertEqual((p.future_win,p.future_overkill,p.future_bust), (1,1,0))

    def test_double_fist_leaves_the_third_tripled_weak_drink(self):
        # After a 3 each, we can take two more 3s and Femme needs exactly 3.
        b = Board((1,12),(14,20),(3,3,3),rules=(2,),
                  patterns=((0,1),),draws=((2,1,1),))
        self.assertEqual(advise(b)[0].future_win,1)

    def test_double_fist_secures_a_known_tripled_finisher(self):
        # Two Checks locate the 15. Taking both 3s leaves us at 9/10.
        d = DiscardChoice((3,10),(10,20),((1,1),(1,1),(2,1),(10,1)),1,
                          rules=(2,),patterns=((1,1),),draws=((1,1,1),))
        plan = next(p for p in advise_discard(d) if p.drop == ((10,1),))
        self.assertEqual(plan.wins,1)

    def test_blind_blessing_cannot_make_a_tripled_weak_glass_safe(self):
        # Even the smallest drink is lethal at 10/13. Blessing a 3 makes it 6.
        d = DiscardChoice((10,13),(15,20),((4,1),(4,1)),1,rules=(2,),
                          patterns=((2,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].busts,1)

    def test_flip_leaves_the_two_untouched_fifteens_for_femme(self):
        # With ten points of room, even a +9 replacement is safe to drink.
        # Whichever side lands, Femme takes 15 for exact overkill.
        d = DiscardChoice((10,20),(15,20),((8,1),(8,1)),1,rules=(2,),
                          patterns=((3,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].overkills,1)

    def test_flip_avoids_blind_fifteen_when_either_replacement_is_safe(self):
        # Both -3 and +9 leave us below 20. Even a remaining 3 finishes.
        d = DiscardChoice((10,20),(17,20),((8,1),(8,1)),1,rules=(2,),
                          patterns=((1,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].wins,1)

    def test_max_bell_counts_both_doubled_drinks(self):
        # Bell is MAX at 46. Two 10s take Femme from 10 to 30.
        d = DiscardChoice((46,60),(10,20),((5,4),(5,4)),1,rules=(1,),
                          patterns=((3,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].overkills,1)

    def test_decree_reverses_future_gains_and_stops_at_zero(self):
        b = Board((1,20),(17,20),(1,1,1),patterns=((0,1),),draws=((1,1,1),),rules=(13,))
        p = advise(b)[0]
        self.assertEqual((p.future_win,p.future_need),(0,8))
        self.assertEqual(advise(replace(b,femme=(1,20)))[0].future_need,20)

    def test_femme_blessing_applies_limit_loss_before_future_win(self):
        b = Board((1,20),(17,20),(1,1,1),patterns=((0,1),),draws=((1,1,1),),rules=(17,))
        p = advise(b)[0]
        self.assertEqual((p.win,p.bust,p.future_win,p.future_bust),(0,0,0,1))

    def test_double_reroll_avoids_busting_on_the_next_weak_drink(self):
        # Keep puts us at 11/13. Another 2 busts us even as Femme hits 21.
        # Rolling all weak bottles leaves us at 11/13 after five turns.
        b = Board((1,13),(9,20),(10,10,10),rules=(1,),placed=False,
                  change_cost=0,patterns=((0,1),),draws=((1,1,1),))
        offer = evaluate_offer(b)
        self.assertEqual((offer.change,offer.keep.future_bust,offer.roll.future_room), (True,1,2))

    def test_last_call_offer_keeps_rules_through_reroll(self):
        b = Board((1,20),(17,20),(1,1,1),patterns=((0,1),),rules=(14,),
                  placed=False,change_cost=0)
        offer = evaluate_offer(b)
        self.assertEqual((offer.keep.future_win,offer.roll.future_win),(0,0))

    def test_brain_fog_keeps_bell_locked_on_later_deals(self):
        d = DiscardChoice((10,21),(5,20),((5,1),(5,1)),1,
                          patterns=((3,1),),draws=((1,1,1),))
        self.assertGreater(advise_discard(d)[0].wins,0)
        fog = advise_discard(replace(d,rules=(9,)))[0]
        self.assertEqual((fog.wins,fog.busts),(0,1))

    def test_armageddon_kiss_transfers_a_nine_and_leaves_a_nine(self):
        # 12 + 9 + 9 reaches the exact overkill target of 30.
        d = DiscardChoice((19,20),(12,20),((9,1),(9,1)),1,rules=(11,),
                          patterns=((3,1),),draws=((1,1,1),))
        self.assertEqual(advise_discard(d)[0].overkills,1)

    def test_kiss_cannot_transfer_a_five_from_three_ones(self):
        d = DiscardChoice((19,20),(14,20),((9,1),(9,1)),1,
                          patterns=((0,1),),draws=((1,1,1),))
        p = advise_discard(d)[0]
        self.assertEqual((p.wins,p.busts),(0,1))


class TestIntoxicationSetup(unittest.TestCase):
    def setUp(self):
        self.kiss = Board((23,32),(22,30),(1,5,5),(1,5,5),((1,2),(4,2),(9,2)))
        self.bless = Board((17,32),(12,30),(1,5,5),(1,5,5),((4,2),(5,2)))

    def test_kiss_setup_needs_enough_extra_overkill_to_pay_for_lost_wins(self):
        # Moving from 55% to 60% overkill cannot pay for 5 points of wins.
        best = advise(self.kiss)[0]
        self.assertAlmostEqual(best.future_win,1)

    def test_same_win_and_bust_odds_favor_future_overkill_over_speed(self):
        # Blessing now can finish sooner, but spending it wastes the later stack.
        best = advise(self.kiss)[0]
        self.assertEqual(best.move,'Drink Left')

    def test_take_five_to_unlock_kiss_and_keep_blessing(self):
        # A 10-point overkill improvement pays for a 2.5-point win drop.
        b = replace(self.kiss, femme=(15,30), cards=((1,1),(4,2),(9,2)))
        plans = advise(b)
        best = plans[0]
        light = next(p for p in plans if p.move == 'Drink Left')
        self.assertEqual((best.own,best.bust,best.win),(5,0,0))
        self.assertEqual((best.setup.key,best.setup.partner,best.setup.meter),(9,4,28))
        self.assertEqual((best.setup.before,best.setup.after),(0,1))
        self.assertGreater(best.future_overkill,light.future_overkill)
        self.assertIsNone(light.setup)
        self.assertGreater(best.setup_bonus,0)
        self.assertLess(best.score-best.setup_bonus,light.score)

    def test_target_level_two_only_if_unlocked(self):
        best = advise(self.bless)[0]
        self.assertEqual((best.own,best.setup.meter,best.setup.partner),(5,22,5))
        self.assertEqual((best.setup.key,best.setup.before,best.setup.after),(4,1,2))
        capped = advise(replace(self.bless,cards=((4,1),(5,1))))[0]
        self.assertEqual(capped.own,1)
        self.assertIsNone(capped.setup)

    def test_weight_real_reveals_instead_of_average_intoxication(self):
        b = Board((11,20),(8,20),(1,5,5),cards=((1,1),(4,1),(9,1)))
        blind = next(p for p in advise(b) if p.move == 'Drink Left')
        known = next(p for p in advise(replace(b,known=(5,1,5))) if p.move == 'Drink Left')
        self.assertLess(11+blind.own,16)
        self.assertEqual(blind.setup, known.setup)
        self.assertEqual(blind.setup.key,9)
        self.assertAlmostEqual(blind.setup_bonus,known.setup_bonus*2/3)

    def test_skip_unhelpful_or_unavailable_thresholds(self):
        b = Board((9,20),(10,20),(1,1,1),cards=((4,1),),patterns=((3,1),))
        self.assertEqual(advise(b)[0].setup.meter,10)
        for board in (replace(b,patterns=((0,1),)), replace(b,rules=(9,)),
                      replace(b,cards=((4,1),(101,1))), replace(b,you=(9,10)),
                      replace(b,femme=(19,20)), replace(b,cards=(),draws=((4,1,1),)),
                      replace(b,draws=((104,1,1),), hand_limit=1)):
            with self.subTest(board=board):
                self.assertIsNone(advise(board)[0].setup)

    def test_spent_card_cannot_earn_its_upgrade(self):
        plans = advise(self.bless)
        spent = [p for p in plans if p.move.startswith('Bless')]
        self.assertTrue(spent)
        self.assertTrue(all(not p.setup or p.setup.key != 4 for p in spent))

    def test_dont_chase_unlock_when_forecast_drops_too_far(self):
        b = Board((12,20),(16,30),(1,5,5),(1,5,5),((1,2),(4,2),(9,2)))
        plans = advise(b)
        gamble = next(p for p in plans if p.move == 'Drink Center')
        self.assertGreater(gamble.setup_bonus,0)
        self.assertGreater(plans[0].future_win-gamble.future_win,.10)
        self.assertEqual(plans[0].move,'Drink Left')

    def test_setup_does_not_replace_a_forced_win(self):
        b = replace(self.kiss, femme=(25,30))
        best = advise(b)[0]
        self.assertTrue(best.forced)
        self.assertIsNone(best.setup)


class TestBoldPlay(unittest.TestCase):
    def test_triple_eight_point_deficit_is_less_than_one_strong_drink(self):
        # Breakthrough can leave a winning 15 with no immediate bust.
        # Bell adds a one-in-three bust for less than one forecast win point.
        b = Board((26,30),(18,30),(3,3,15),cards=((5,1),(6,1)),rules=(2,))
        self.assertTrue(advise(b)[0].move.startswith('Smash'))

    def test_discard_protects_wins_when_neither_hand_can_overkill(self):
        # Bell wins 15/48 forecasts, Breakthrough only 10/48.
        d = DiscardChoice((22,30),(17,30),((5,1),(6,1)),1)
        self.assertEqual(advise_discard(d)[0].keep,((5,1),))

    def test_equal_bust_does_not_allow_losing_fifteen_win_points(self):
        b = Board((16,20),(17,20),(1,1,15),cards=((9,1),(8,1)))
        best = advise(b)[0]
        self.assertTrue(best.move.startswith('Heaven or Hell'))
        self.assertAlmostEqual(best.future_win,1)

    def setUp(self):
        self.board = Board((17,20), (14,20), (1,1,5), cards=((5,2),(6,2)))

    def test_bell_can_win_now_when_smash_cannot(self):
        plans = advise(self.board)
        best = plans[0]
        safe = next(p for p in plans if p.move.startswith('Smash'))
        self.assertEqual((safe.win, safe.bust), (0,0))
        self.assertEqual(best.move, 'Bell → take Left')
        self.assertAlmostEqual(best.win, 1/3)
        self.assertAlmostEqual(best.bust, 1/3)
        self.assertTrue(worth_risk(best, safe))

    def test_same_hand_holds_back_when_bell_cannot_finish(self):
        plans = advise(replace(self.board, femme=(12,20)))
        bell = next(p for p in plans if p.move.startswith('Bell'))
        self.assertEqual((plans[0].move, plans[0].bust), ('Smash Left',0))
        self.assertEqual(bell.win,0)
        self.assertFalse(worth_risk(bell, plans[0]))

    def test_risk_can_buy_an_overkill(self):
        plans = advise(replace(self.board, pool=(1,1,15)))
        best = plans[0]
        safe = next(p for p in plans if p.move.startswith('Smash'))
        self.assertEqual((best.move, best.win), ('Bell → take Left',.5))
        self.assertAlmostEqual(best.overkill,1/3)
        self.assertAlmostEqual(best.bust,1/3)
        self.assertEqual((safe.overkill, safe.bust),(0,0))

    def test_forecast_loss_limits_a_gamble_even_with_overkill(self):
        safe = next(p for p in advise(self.board) if p.move.startswith('Smash'))
        gamble = replace(safe, win=.4, overkill=.4, bust=.5,
                         future_win=.45, future_overkill=.4, future_bust=.55)
        self.assertFalse(worth_risk(gamble, safe))

    def test_added_risk_needs_a_payoff(self):
        safe = next(p for p in advise(self.board) if p.move.startswith('Smash'))
        self.assertFalse(worth_risk(replace(safe,bust=.25), safe))
        self.assertFalse(worth_risk(replace(safe,bust=.25,future_win=safe.future_win+.01), safe))
        self.assertTrue(worth_risk(replace(safe,bust=.25,win=.15), safe))


class TestOverkill(unittest.TestCase):
    def test_spend_for_overkill_even_when_a_normal_win_is_available(self):
        b = Board((12,20),(15,20),(1,1,9),(1,1,9),((4,1),(2,1)))
        best, *rest = advise(b)
        self.assertEqual(best.move, 'Bless Right → Double-Fist Left + Center')
        self.assertEqual((best.win,best.overkill,best.future_overkill,best.bust), (1,1,1,0))
        ordinary = next(p for p in rest if p.move == 'Double-Fist Left + Center')
        self.assertEqual((ordinary.win,ordinary.overkill), (1,0))

    def test_overkill_is_a_subset_of_wins_at_exactly_ten_over(self):
        b = Board((22,35),(15,20),(1,5,5),(1,None,None),((4,2),))
        p = advise(b)[0]
        self.assertEqual((p.win,p.overkill,p.bust), (1,.5,0))
        self.assertEqual(advise(replace(b,femme=(14,20)))[0].overkill, 0)
        bust = advise(Board((19,20),(15,20),(15,15,15)))[0]
        self.assertEqual((bust.win,bust.overkill,bust.bust), (0,0,1))

    def test_keep_certain_win_over_risky_overkill(self):
        b = Board((16,20),(17,20),(1,5,5),cards=((9,1),(8,1)))
        plans = advise(b)
        gamble = next(p for p in plans if p.move.startswith('Heaven'))
        self.assertGreater(gamble.overkill, 0)
        self.assertLess(gamble.win, 1)
        self.assertTrue(plans[0].forced)
        self.assertTrue(plans[0].move.startswith('Pukey Kiss'))

    def test_blind_bless_replans_for_each_public_reveal(self):
        b = Board((17,20),(13,20),(1,5,5),cards=((4,1),(9,1)))
        p = advise(b)[0]
        self.assertEqual((p.move,p.win,p.bust), ('Bless Left',1,0))
        self.assertIn('2 → Pukey Kiss → take Center', p.note)
        self.assertIn('10 → Pukey Kiss → take Left', p.note)
        p = advise(replace(b,you=(11,20),femme=(15,20),cards=((4,1),(2,1))))[0]
        self.assertEqual((p.move,p.win,p.bust), ('Bless Left',1,0))
        self.assertIn('2 → Drink Left', p.note)
        self.assertIn('10 → Double-Fist Center + Right', p.note)

    def test_overkill_odds_propagate_through_check_and_blind_bless(self):
        b = Board((16,20),(10,20),(1,5,5),cards=((4,1),(4,1),(9,1),(1,1)))
        plans = advise(replace(b, evidence=Evidence(stacking_confirmed=True)))
        self.assertEqual((plans[0].move,plans[0].overkill), ('Check Left',1))
        blind = next(p for p in plans if p.move == 'Bless Left')
        self.assertAlmostEqual(blind.overkill, 2/3)
        self.assertEqual(blind.win, 1)

    def test_stack_until_capped(self):
        b = Board((10,20),(0,20),(1,1,5),(None,None,5),((4,1),(4,1),(2,1)))
        p = advise(b)[0]
        self.assertEqual((p.move,p.foe), ('Bless Right → Bless Right → Double-Fist Left + Center',20))
        p = advise(replace(b,you=(46,60),femme=(0,80),cards=((4,4),)*3+((2,1),)))[0]
        self.assertEqual((p.move.count('Bless'),p.foe,p.overkill), (2,99,1))

    def test_bless_water_and_per_glass_liver_floor(self):
        b = Board((12,20),(0,60),(-3,5,5),(-3,None,None),((4,1),))
        p = advise(b)[0]
        self.assertEqual((p.move,p.own), ('Bless Left → Drink Left',-6))
        b = Board((12,20),(0,60),(1,5,9),(1,5,9),((104,1),(2,1)))
        p = next(p for p in advise(b) if p.move == 'Double-Fist Left + Center')
        self.assertEqual(p.own,1)
        b = replace(b,you=(17,20),cards=((104,1),(9,1)))
        p = next(p for p in advise(b) if p.move == 'Pukey Kiss → take Left')
        self.assertEqual((p.own,p.foe),(0,7))

    def test_halving_seven_to_three_survives_with_four_room(self):
        b = Board((14,18),(15,20),(2,5,15),(2,5,15),((2,2),))
        p = next(p for p in advise(b) if p.move == 'Double-Fist Left + Center')
        self.assertAlmostEqual(p.own,6.6)
        self.assertEqual((p.win,p.overkill,p.bust), (.1,.1,.9))

    def test_last_call_resolves_kiss_hits_separately(self):
        b = Board((16,20),(18,20),(5,5,5),cards=((4,1),(9,1)))
        self.assertEqual(advise(b)[0].overkill,1)
        self.assertEqual(advise(replace(b,rules=(14,)))[0].win,0)
        b = Board((10,20),(15,20),(1,1,15),(1,None,15),((2,1),),rules=(14,))
        self.assertEqual(advise(b)[0].overkill,1)

    def test_change_for_better_overkill_only_if_win_is_preserved(self):
        b = Board((22,35),(19,20),(1,1,1),cards=((4,2),(2,1)),placed=False,
                  change_cost=0,patterns=((3,1),))
        offer = evaluate_offer(b)
        self.assertEqual((offer.keep.win,offer.keep.overkill,offer.roll.overkill), (1,0,1))
        self.assertTrue(offer.change)
        self.assertIn('overkill', offer.reason)
        self.assertFalse(evaluate_offer(replace(b,coins=0,change_cost=5)).change)
        risky = evaluate_offer(replace(b,you=(22,25)))
        self.assertLess(risky.roll.win,1)
        self.assertFalse(risky.change)

    def test_sampling_all_wins_does_not_prove_a_win(self):
        b = Board((12,20),(19,20),(1,1,1),cards=((10,1),(1,1),(1,1),(1,1)),
                  reset_pool=tuple((k,1) for k in range(1,11)))
        plans = advise(b)
        redraw = next(p for p in plans if p.move == 'Resetting Shot')
        self.assertTrue(redraw.sampled)
        self.assertEqual(redraw.win,1)
        self.assertFalse(redraw.forced)
        self.assertTrue(plans[0].forced)

    def test_decree_can_overkill_with_blessed_water(self):
        b = Board((10,20),(16,20),(-3,1,1),(-3,None,None),
                  ((4,1),)*3+((2,1),),rules=(13,),evidence=Evidence(stacking_confirmed=True))
        p = advise(b)[0]
        self.assertEqual((p.own,p.foe,p.overkill),(2,24,1))

    def test_future_overkill_is_separate_from_current_turn(self):
        b = Board((9,26),(16,20),(1,1,1),cards=((4,1),(4,1),(2,1)),
                  patterns=((2,1),),draws=((1,1,1),))
        p = advise(b)[0]
        self.assertEqual((p.win,p.overkill), (0,0))
        self.assertEqual((p.future_win,p.future_overkill), (1,1))

    def test_discard_values_a_future_stack(self):
        b = DiscardChoice((12,25),(15,20),((4,1),(4,1),(2,1),(1,1)),1,patterns=((1,1),))
        best = advise_discard(b)[0]
        self.assertEqual(best.keep.count((4,1)),2)
        self.assertGreater(best.overkills,0)
        self.assertLessEqual(best.overkills,best.wins)


class TestStrategy(unittest.TestCase):
    def setUp(self):
        self.board = Board((7, 15), (14, 18), (1, 1, 5))

    def test_two_reveals(self):
        b = replace(self.board, known=(None, 1, 1))
        self.assertEqual(ranges(b), [[5], [1], [1]])

    def test_blind_symmetry(self):
        results = advise(self.board)
        self.assertEqual(len(results), 3)
        self.assertEqual(len(set(round(p.score, 7) for p in results)), 1)
        self.assertAlmostEqual(results[0].win, 1/3)

    def test_reveals_not_shelf_order(self):
        for pool in itertools.permutations((-3, 1, 9)):
            b = replace(self.board, pool=pool, known=(1, None, None))
            self.assertEqual(len(layouts(b)), 2)
            self.assertEqual(advise(b), advise(replace(b,pool=(-3,1,9))))

    def test_force(self):
        b = replace(self.board, known=(5,None,None), cards=((2,1),))
        p = advise(b)[0]
        self.assertEqual((p.move,p.win,p.bust), ('Double-Fist Center + Right',1,0))

    def test_bless(self):
        b = Board((12, 24), (11, 28), (1,1,9), (None,9,None), ((2,1),(4,1)))
        p = advise(b)[0]
        self.assertEqual((p.win,p.foe,p.own),(1,18,2))
        self.assertEqual(p.move,'Bless Center → Double-Fist Left + Right')

    def test_check(self):
        b = replace(self.board, you=(12,15),cards=((1,1),))
        p=advise(b)[0]
        self.assertTrue(p.move.startswith('Check'))
        self.assertEqual(p.bust,0)
        self.assertAlmostEqual(p.win,.5)

    def test_check_bonus(self):
        b = Board((37,40),(18,23),(1,5,5),cards=((1,4),))
        p = advise(b)[0]
        self.assertAlmostEqual(p.win, 1 - .1/3)
        self.assertAlmostEqual(p.bust,.1/3)

    def test_identical_save_cards(self):
        b = replace(self.board,pool=(5,5,5),cards=((1,2),(6,2)))
        self.assertTrue(advise(b)[0].move.startswith('Drink'))

    def test_boost_stack_and_water(self):
        b = replace(self.board,pool=(-3,5,9),known=(-3,None,None),boosts=(2,1,1))
        self.assertEqual(ranges(b),[[-6],[5,9],[5,9]])
        self.assertEqual(advise(b)[0].move,'Drink Left')

    def test_limits(self):
        b = replace(self.board,pool=(5,5,5),you=(10,15))
        self.assertEqual(advise(b)[0].bust,1)
        self.assertEqual(advise(b)[0].win,0)
        self.assertEqual(advise(replace(b,cards=((6,1),)))[0].win,1)

    def test_invalid_reveal(self):
        with self.assertRaises(ValueError):
            advise(replace(self.board,known=(9,None,None)))

    def test_rank(self):
        self.assertEqual(level(1,4,(13,23)),2)
        self.assertEqual(level(1,1,(13,23)),1)
        self.assertEqual(level(5,4,(9,23)),0)
        self.assertEqual(level(1,4,(13,23),(9,)),0)

    def test_bell(self):
        b = Board((47,50),(80,90),(1,5,5),(1,None,None),((5,4),))
        p = advise(b)[0]
        self.assertEqual((p.win,p.foe,p.own),(1,10,1))

    def test_unavailable(self):
        self.assertFalse(any('Check' in p.move for p in advise(replace(self.board,you=(0,15),cards=((1,4),)))))


class TestTricks(unittest.TestCase):
    def setUp(self):
        self.board = Board((12,15), (14,18), (5,5,5))

    def test_flip_changes_offer_and_adapts(self):
        b = replace(self.board, placed=False, change_cost=0)
        self.assertTrue(evaluate_offer(b).change)
        b = replace(b, cards=((8,1),))
        offer = evaluate_offer(b)
        # A fresh set sacrifices a little immediate win probability, but
        # leaves more ways to survive and win over the next four turns.
        self.assertTrue(offer.change)
        self.assertLess(offer.roll.win, offer.keep.win)
        self.assertLess(offer.roll.bust, offer.keep.bust)
        self.assertGreater(offer.roll.future_win, offer.keep.future_win)
        # The 50% to 70.5% forecast improvement is worth half the balance.
        self.assertTrue(evaluate_offer(replace(b,change_cost=100,coins=200)).change)
        self.assertTrue(offer.keep.move.startswith('Heaven or Hell'))
        self.assertEqual((offer.keep.win, offer.keep.bust), (.5,.5))
        self.assertEqual(advise(replace_glass(self.board, 1, -3))[0].move, 'Drink Center')

    def test_flip_rank_changes_speed_only(self):
        b = Board((39,42), (14,18), (5,5,5))
        for rank, speed in enumerate((100,50,25,10), 1):
            p = advise(replace(b, cards=((8,rank),)))[0]
            self.assertIn(f'{speed}%', p.note)
            self.assertEqual(p.win, .5)

    def test_replaced_unknown_remains_uncertain(self):
        b = replace(self.board, pool=(1,1,5), boosts=(3,1,1))
        after = replace_glass(b, 0, 9)
        self.assertEqual(after.boosts, (1,1,1))
        self.assertEqual(ranges(replace(after,known=(9,1,None))), [[9],[1],[1,5]])
        known = replace_glass(replace(b, known=(5,None,None)), 0, 9)
        self.assertEqual(ranges(known), [[9],[1],[1]])

    def test_doping_is_delayed(self):
        p = advise(replace(self.board, cards=((7,1),)))[0]
        self.assertEqual(p.bust, 1)
        self.assertFalse(p.move.startswith('Doping'))
        b = Board((14,45), (0,48), (1,1,1), cards=((7,2),(2,1)))
        plan = advise(b)[0]
        self.assertTrue(plan.move.startswith('Doping → Double-Fist'))
        self.assertEqual(plan.own, 2)
        self.assertIn('2 Lv. 2 Liver cards', plan.note)
        self.assertTrue(advise(replace(b, cards=((2,1),), doping=2))[0].move.startswith('Double-Fist'))

    def test_reset_uniform_pool_and_passives(self):
        b = replace(self.board, cards=((10,1),(2,1),(101,1)), reset_pool=((6,1),(2,1)))
        p = advise(b)[0]
        self.assertEqual((p.move,p.win,p.bust), ('Resetting Shot',.5,.5))
        self.assertIn('1 other active card', p.note)
        self.assertEqual([n for _,n in reset_hands(b.reset_pool,2)], [1,2,1])
        self.assertFalse(any(p.move == 'Resetting Shot' for p in advise(replace(b, reset_pool=()))))

    def test_reset_bonus_check(self):
        b = Board((42,45), (20,25), (1,1,5), reset_pool=((1,1),))
        for rank, chance in enumerate((0,.25,.5,1), 1):
            plans = advise(replace(b, cards=((10,rank),)))
            reset = next((p for p in plans if p.move == 'Resetting Shot'), None)
            if not chance:
                self.assertIsNone(reset)
            else:
                self.assertAlmostEqual(reset.bust, (1-chance)/3)

    def test_large_redraw_sample_is_stable(self):
        pool = tuple((k,1) for k in range(1,11))
        sample = reset_hands(pool, 4)
        self.assertEqual(sum(n for _,n in sample), 40)
        reset_hands.cache_clear()
        self.assertEqual(reset_hands(pool, 4), sample)

    def test_save_cards_for_forced_win_and_skip_locked(self):
        b = replace(self.board, cards=((7,4),(8,4),(10,4)), reset_pool=((1,1),))
        self.assertTrue(advise(replace(b, you=(7,15)))[0].move.startswith('Drink'))
        self.assertTrue(all(p.move.startswith('Drink') for p in advise(replace(b, rules=(9,)))))


SAFE_TURN = Board((7,20), (15,72), (1,1,5), known=(1,None,None),
                  cards=((1,3),(2,3),(3,3),(5,1),(5,1)), turn=9,
                  draws=((1,3,70),(2,3,20),(3,3,10)),
                  patterns=((1,45),(2,45),(0,5),(3,5)))


class TestPlanning(unittest.TestCase):
    def test_all_level_boundaries_and_brain_fog(self):
        for key, rank, rules in itertools.product(range(1,11), range(1,5), ((),(9,))):
            at = threshold(key,rank,75,rules)
            self.assertEqual(level(key,4,(at,75),rules),rank)
            self.assertEqual(level(key,4,(at-1,75),rules),rank-1)
            self.assertEqual(level(key,1,(at,75),rules),1)

    def test_double_fist_halving_changes_survival_and_win(self):
        for meter,prob in ((13,0),(14,.10),(26,.25),(38,.50)):
            b = Board((meter,meter+5),(0,5),(1,5,5),known=(1,5,5),cards=((2,4),))
            p = next(p for p in advise(b) if p.move == 'Double-Fist Left + Right')
            self.assertAlmostEqual(p.own,6-3*prob)
            self.assertAlmostEqual(p.bust,1-prob)
            self.assertAlmostEqual(p.win,prob)

    def test_cooling_recalculates_double_fist_and_bell(self):
        b = Board((22,30),(0,10),(5,5,5),cards=((2,4),(3,4),(5,4)))
        plans = {p.move:p for p in advise(b)}
        self.assertAlmostEqual(plans['Bell → take Left'].win,.7)
        self.assertAlmostEqual(plans['Cool Off → Bell → take Left'].win,.5)
        b = replace(b,you=(14,24))
        plans = {p.move:p for p in advise(b)}
        self.assertNotIn('Cool Off → Bell → take Left',plans)
        self.assertAlmostEqual(plans['Double-Fist Center + Right'].own,9.5)
        self.assertEqual(plans['Cool Off → Double-Fist Center + Right'].own,2)

    def test_use_blessing_before_cooling_locks_it(self):
        b = Board((10,12),(0,10),(5,5,5),cards=((4,1),(3,1)))
        best = advise(b)[0]
        self.assertTrue(best.move.startswith('Bless Left → Cool Off → Drink'))
        self.assertEqual((best.win,best.bust),(.5,0))

    def test_higher_card_power_can_reverse_cooling_decision(self):
        low = Board((15,19),(17,72),(1,1,1),cards=((3,3),(1,1),(2,1)))
        high = replace(low,cards=((3,3),(1,2),(2,2)))
        self.assertTrue(advise(low)[0].move.startswith('Cool Off'))
        self.assertTrue(advise(high)[0].move.startswith('Drink'))

    def test_locked_and_unreachable_cards_lose_combo_credit(self):
        pair = ((1,2),(4,2))
        self.assertEqual(reserve(pair,4,30,6),reserve(((1,1),),4,30,6))
        self.assertGreater(reserve(pair,5,30,6),reserve(((1,1),),5,30,6))
        self.assertEqual(reserve(((8,4),),4,30,39),reserve(((8,1),),4,30,39))
        for k in (1,2,3,4,5,6,7,9,10):
            self.assertGreater(reserve(((k,4),),1,30,48),reserve(((k,1),),1,30,48))

    def test_save_cool_off_with_known_or_deduced_one(self):
        for known in ((1,None,None), (None,5,None), (None,None,1)):
            b = replace(SAFE_TURN, known=known)
            best = advise(b)[0]
            self.assertTrue(best.move.startswith('Drink '))
            self.assertEqual((best.own, best.bust), (1,0))

    def test_same_meter_different_limits(self):
        b = Board((7,20),(15,72),(5,5,5),cards=((3,3),))
        self.assertTrue(advise(b)[0].move.startswith('Drink '))
        plans = advise(replace(b,you=(7,12)))
        self.assertTrue(plans[0].move.startswith('Cool Off'))
        self.assertEqual((plans[0].own, plans[0].bust), (-2,0))
        self.assertEqual(next(p for p in plans if p.move=='Drink Left').bust, 1)

    def test_check_avoids_risky_drink_without_cooling(self):
        b = Board((15,20),(15,72),(1,1,5),cards=((1,3),(3,3)))
        best = advise(b)[0]
        self.assertTrue(best.move.startswith('Check '))
        self.assertEqual((best.own,best.bust), (1,0))

    def test_full_hand_check_improves_drinks_and_avoids_overflow(self):
        b = replace(SAFE_TURN, you=(12,20), femme=(32,72), known=(None,)*3,
                    cards=((1,3),(2,3),(2,3),(3,3),(3,3),(5,1)), turn=18)
        plans = advise(b)
        check = plans[0]
        blind = next(p for p in plans if p.move == 'Drink Left')
        self.assertTrue(check.move.startswith('Check '))
        self.assertLess(check.own, blind.own)
        self.assertGreater(check.foe, blind.foe)
        self.assertEqual((check.overflow,blind.overflow), (0,1))

    def test_draw_value_tracks_kept_cards_only(self):
        # One slot. Keep Check over Double-Fist but take Cool Off over either.
        cards = ((2,1),)
        draws = ((1,1,3),(3,1,1))
        check = reserve(((1,1),),4,40,16)
        cool = reserve(((3,1),),4,40,16)
        self.assertAlmostEqual(draw_reserve(cards,1,4,40,16,draws,1), (3*check+cool)/4)
        self.assertAlmostEqual(draw_reserve(cards,1,4,40,16,draws,2), (9*check+7*cool)/16)

    def test_cooling_value_depends_on_reachable_rank(self):
        self.assertEqual(cool_effect(7,1), (7,3))
        self.assertEqual(cool_effect(14,2), (8,2))
        self.assertEqual(cool_effect(38,4), (10,1))
        def saved(rank, cap):
            return reserve(((3,rank),), cap-7, 50, 7)
        self.assertEqual(saved(1,14),saved(2,14))
        self.assertGreater(saved(2,15),saved(1,15))

    def test_forecast_waits_for_danger_after_check(self):
        # A single strong bottle can always be avoided with one Check.
        # Four safe drinks should leave two points of room, with Cool Off held.
        for strong in (0,1):
            _, _, bust, room, _ = forecast(13,19,60,((3,3),(1,3)),6,
                                           ((1,3,1),),((strong,1),),0,20)
            self.assertEqual((bust,room), (0,2))

    def test_survival_and_overflow(self):
        b = Board((10,12),(14,72),(1,1,1),cards=((1,1),(3,1)),hand_limit=2)
        plans = advise(b)
        drink = next(p for p in plans if p.move == 'Drink Left')
        self.assertEqual((drink.bust, drink.overflow), (0,1))
        self.assertTrue(plans[0].move.startswith('Cool Off'))
        self.assertLess(plans[0].future_bust, drink.future_bust)
        self.assertEqual(plans[0].overflow, 0)

    def test_draws_and_terminal_outcomes(self):
        # A hand full of weak bottles cannot lose or win in just one turn here.
        b = Board((1,20),(0,5),(1,1,1),patterns=((0,1),),draws=((1,1,1),))
        p = advise(b)[0]
        self.assertEqual((p.win,p.future_win,p.future_bust), (0,1,0))
        lost = advise(replace(b,you=(19,20)))[0]
        self.assertEqual((lost.future_win,lost.future_bust,lost.overflow), (0,1,0))

    def test_extra_draws_and_kiss(self):
        b = Board((14,18),(1,72),(1,1,1),cards=((2,1),(7,2),(9,1)),hand_limit=3)
        plans = {p.move:p for p in advise(b)}
        self.assertEqual(plans['Pukey Kiss → take Left'].overflow,0)
        self.assertEqual(plans['Double-Fist Center + Right'].overflow,1)
        self.assertEqual(plans['Doping → Double-Fist Center + Right'].overflow,2)

    def test_discard_duplicates_and_passives(self):
        b = DiscardChoice((10,20),(10,72),((201,1),(202,1),(1,1),(3,1),(5,1),(5,1)),2)
        best = advise_discard(b)[0]
        self.assertEqual(best.drop, ((201,1),(202,1)))
        self.assertEqual(best.keep.count((5,1)),2)
        self.assertEqual(best,advise_discard(replace(b,cards=b.cards[::-1]))[0])
        self.assertFalse(advise_discard(replace(b,required=7,blocked=1)))

    def test_discard_changes_with_pressure(self):
        b = DiscardChoice((11,12),(10,70),((1,1),(3,1),(6,1)),1)
        self.assertIn((6,1),advise_discard(b)[0].keep)
        near_win = replace(b,you=(10,24),femme=(68,72))
        self.assertIn((1,1),advise_discard(near_win)[0].keep)


class TestRuleChoice(unittest.TestCase):
    def setUp(self):
        self.choice = RuleChoice(9, 200, 514, (10,12), (14,72),
                                 ((1,3),(2,3),(4,3),(5,1),(8,4)), 4)

    def test_brain_fog(self):
        move, reason = advise_rule(self.choice)
        self.assertEqual(move, 'Change')
        self.assertIn('5 of 5', reason)
        self.assertEqual(advise_rule(replace(self.choice, cards=()))[0], 'Accept')

    def test_price_and_rule_changes(self):
        self.assertEqual(advise_rule(replace(self.choice, coins=199))[0], 'Accept')
        self.assertEqual(advise_rule(replace(self.choice, change_cost=None))[0], 'Check price')
        self.assertEqual(advise_rule(replace(self.choice, rule=3))[0], 'Accept')
        self.assertEqual(advise_rule(replace(self.choice, rule=88))[0], 'Review rule')


class TestOffers(unittest.TestCase):
    def test_free_roll_breaks_a_close_forecast_tie_with_lower_bust(self):
        # Neither option wins now or overkills. Change cuts immediate bust
        # from one in three to one in five for less than a point of wins.
        b = Board((18,20),(9,20),(1,5,5),cards=((4,1),(1,1)),
                  placed=False,change_cost=0)
        self.assertTrue(evaluate_offer(b).change)

    def test_free_roll_explains_an_overkill_gain_at_equal_win_odds(self):
        b = Board((16,20),(16,20),(1,1,1),cards=((8,1),(9,1)),
                  placed=False,change_cost=0)
        offer = evaluate_offer(b)
        self.assertTrue(offer.change)
        self.assertIn('overkill',offer.reason)

    def test_free_reroll_cannot_buy_a_faster_finish_at_too_high_a_cost(self):
        b = Board((24,30),(14,30),(1,1,1),cards=((4,2),(5,2)),
                  placed=False,change_cost=0)
        self.assertFalse(evaluate_offer(b).change)

    def setUp(self):
        self.board = Board((12,15), (14,18), (5,5,5), placed=False, change_cost=0, coins=200)

    def test_free_roll_under_pressure(self):
        result = evaluate_offer(self.board)
        self.assertTrue(result.change)
        self.assertEqual(result.keep.bust, 1)
        self.assertAlmostEqual(result.roll.bust, .5)

    def test_paid_roll_and_balance(self):
        b = replace(self.board, change_cost=20)
        self.assertTrue(evaluate_offer(b).change)
        for balance in (19, 0, None):
            self.assertFalse(evaluate_offer(replace(b, coins=balance)).change)
        self.assertFalse(evaluate_offer(replace(b, change_cost=None)).change)

    def test_marginal_paid_roll(self):
        b = replace(self.board, you=(2,22), femme=(2,48), pool=(1,5,5))
        self.assertTrue(evaluate_offer(b).change)
        self.assertFalse(evaluate_offer(replace(b, change_cost=20)).change)
        self.assertFalse(evaluate_offer(replace(b, pool=(1,1,1))).change)

    def test_win_and_ties(self):
        b = replace(self.board, cards=((6,1),))
        self.assertEqual(evaluate_offer(b).keep.win, 1)
        self.assertFalse(evaluate_offer(b).change)
        self.assertFalse(evaluate_offer(replace(self.board, patterns=((3,1),))).change)

    def test_weighted_patterns_and_cards(self):
        b = replace(self.board, patterns=((1,3),(2,1)))
        self.assertAlmostEqual(evaluate_offer(b).roll.bust, 5/12)
        self.assertAlmostEqual(evaluate_offer(replace(b, cards=((1,1),))).roll.bust, 1/12)

    def test_rule_scaling(self):
        b = replace(self.board, patterns=((0,1),))
        self.assertEqual(evaluate_offer(replace(b,rules=(1,))).roll.own, 2)
        self.assertEqual(evaluate_offer(replace(b,rules=(2,))).roll.bust, 1)
        self.assertEqual(evaluate_offer(replace(b,rules=(11,))).roll.own, -3)

    def test_no_changes_after_shuffle(self):
        with self.assertRaises(ValueError):
            evaluate_offer(replace(self.board, placed=True))
        with self.assertRaises(ValueError):
            evaluate_offer(replace(self.board, known=(5,None,None)))


@unittest.skipUnless(sys.platform == 'win32','Windows adapter')
class TestBoundary(unittest.TestCase):
    @patch('game_feed.win32gui.IsWindow', return_value=True)
    @patch('game_feed.process.GetWindowThreadProcessId', return_value=(1, 2))
    def test_active_rules_reach_live_discard_forecast(self, _pid, _window):
        import runpy
        m = object.__new__(Match)
        m.window, m.pid = 1,2
        m.main, m.progress = 10000,20000
        m.main_type, m.progress_type, m.rule_type = 1,2,3
        m.live = lambda *_: True
        m.integer = {10000+0x37c:7,30000+0x34:14}.__getitem__
        m.array = {10000+0x2b8:(30000,)}.__getitem__
        m.ptr = {10000+0x2b0:0}.__getitem__
        m.discard_choice = lambda turn: DiscardChoice(
            (1,20),(17,20),((1,1),(1,1)),1,patterns=((0,1),))
        decision = m.poll()
        self.assertEqual(decision.rules,(14,))
        panel = runpy.run_path('coach.pyw')['describe'](decision)
        self.assertIn('Win 0%',panel['odds'])
        self.assertIn('Last Call',panel['odds'])

    def test_panel_labels_tripled_overkill_as_conditional_in_each_phase(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = Board((1,40),(22,30),(3,3,3),rules=(2,),
                  patterns=((3,1),),draws=((1,1,1),))
        d = DiscardChoice((4,40),(25,30),((1,1),(1,1)),1,
                          rules=b.rules,patterns=b.patterns,draws=b.draws)
        for state, field in ((b,'outlook'),(replace(b,placed=False),'outlook'),(d,'odds')):
            estimate = describe(state)[field]
            self.assertIn('if Triple stays',estimate)
            self.assertIn('Overkill 100%',estimate)

    def test_last_call_panel_shows_conditional_gap_in_both_phases(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = Board((1,20),(17,20),(1,1,1),rules=(14,),patterns=((0,1),))
        for placed in (False,True):
            panel = describe(replace(b,placed=placed))
            self.assertIn('if Last Call stays',panel['outlook'])
            self.assertIn('Femme   4.0',panel['outlook'])

    def test_discard_active_and_stale_selection(self):
        m = object.__new__(Match)
        m.main, m.progress, m.soul = 10000,20000,30000
        m.selection_type, m.card_type, m.soul_type = 1,2,3
        m.hand_widgets = [(40000,4)]
        m.next_hand_search = float('inf')
        m.live = lambda *_: True
        fields = {20000+0x234:4,30000+0x250:2,20000+0x308:7,50000+0x58:1,10000+0x37c:7}
        m.integer = fields.__getitem__
        m.flag = lambda _: 0
        m.ptr = lambda _: self.fail('Stale discard selection read')
        self.assertEqual(m.capacity(), 6)
        self.assertIsNone(m.discard_choice(7))
        m.flag = lambda _: 1
        m.ptr = {40000+0x570:50000}.__getitem__
        eligible = tuple(range(60000,130000,10000))
        m.array = lambda addr,limit: eligible if addr == 50000+0x38 else (70000,)
        m.read = lambda addr,n: b'\1\0' if addr == 60000+0x130 else b'\0\0'
        fields.update({o+0x34:1 for o in eligible[1:]})
        m.ranks = lambda: {}
        m.meter = lambda _: (1,20)
        m.patterns = lambda: ()
        m.draw_weights = lambda: DEFAULT_DRAWS
        b = m.discard_choice(7)
        self.assertEqual((b.blocked,len(b.cards),b.selected,b.required),(1,6,((1,1),),1))

    def test_setup_panel_shows_target_and_held_partner(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = Board((23,32),(15,30),(1,5,5),(1,5,5),((1,1),(4,2),(9,2)))
        # At the reference five-turn span, the upgrade wins the comparison.
        b = replace(b, evidence=Evidence(depth=4))
        panel = describe(b)
        self.assertEqual(panel['move'],'Drink Center or Right')
        for fragment in ('28/32','Pukey Kiss','Blessing'):
            self.assertIn(fragment,panel['setup'])
        self.assertIn('Overkill',panel['odds'])
        self.assertEqual(describe(replace(b,femme=(25,30)))['setup'],'')
        shelf = replace(b,known=(None,)*3,placed=False,change_cost=None)
        self.assertIn('28/32',describe(shelf)['setup'])

    def test_free_reroll_panel_shows_the_cost_of_extra_overkill(self):
        import runpy
        b = Board((11,20),(18,20),(1,1,1),cards=((8,1),(5,1)),
                  placed=False,change_cost=0)
        panel = runpy.run_path('coach.pyw')['describe'](b)
        self.assertEqual(panel['move'],'Change')
        self.assertIn('7-turn est. · Overkill +12.5 pts · Win −',panel['tradeoff'])

    def test_discard_panel_compares_overkill_to_best_win_forecast(self):
        import runpy
        d = DiscardChoice((26,40),(15,20),((9,2),(3,2),(4,2)),1,rules=(1,))
        # Keeping Blessing buys 11 extra overkills for one lost win in 48.
        panel = runpy.run_path('coach.pyw')['describe'](d)
        self.assertIn('6-turn est. · Overkill +22.9 pts · Win −2.1 pts',panel['tradeoff'])

    def test_bold_panel_compares_a_safer_play(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = Board((17,20),(14,20),(1,1,15),cards=((5,2),(6,2)))
        panel = describe(b)
        self.assertIn('Bold play',panel['tradeoff'])
        self.assertIn('Overkill now 0% → 33%',panel['tradeoff'])
        self.assertIn('7-turn est. · Overkill +33.3 pts · Win −9.2 pts',panel['tradeoff'])
        self.assertIn('Bust 33%',panel['odds'])
        self.assertIn('Safer   Smash Left',panel['extra'])
        self.assertIn('Bust 0%',panel['extra'])
        self.assertEqual(describe(replace(b,pool=(1,1,5),femme=(12,20)))['tradeoff'],'')

    def test_overkill_panel(self):
        import runpy
        coach = runpy.run_path('coach.pyw')
        b = Board((12,20),(15,20),(1,1,9),(1,1,9),((4,1),(2,1)))
        data = coach['describe'](b)
        self.assertIn('Overkill 100%',data['odds'])
        self.assertIn('Overkill 0%',data['extra'])
        self.assertIn('30',data['target'])
        self.assertIn('+15',data['target'])
        shelf = coach['describe'](replace(b,placed=False,known=(None,)*3))
        self.assertIn('Overkill',shelf['roll'])
        self.assertIn('Overkill',shelf['odds'])
        self.assertEqual(coach['percent'](.9999),'>99%')
        self.assertEqual(coach['percent'](.0001),'<1%')

    def test_blessing_opens_final_glass_after_card_is_spent(self):
        m = object.__new__(Match)
        m.main, m.drink_type, m.pending_flip = 0,1,False
        m.previous = Board((12,20),(15,20),(1,1,5),(1,1,None))
        m.array = lambda addr: [20000,30000,10000]
        m.flag = lambda addr: 1
        m.live = lambda *_: True
        m.integer = lambda addr: 5 if addr//10000==3 else 1
        m.ptr = lambda addr: addr if addr%10000 in (0x1b8,0x2e0) else 0
        m.read = lambda addr,n: (struct.pack('<d',addr//10000*26) if n==8 else
                                 struct.pack('<f',2 if addr//10000==3 else 1))
        for _ in range(2):
            placed, known, boosts = m.glasses()
            self.assertEqual((placed,known,boosts), (True,(1,1,5),(1,1,2)))
            m.follow_cards(replace(m.previous,known=known,boosts=boosts))

    def test_cool_off_panel_shows_tradeoff(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        saved = describe(replace(SAFE_TURN, evidence=Evidence(depth=4)))
        self.assertIn('8/20',saved['note'])
        self.assertIn('Save Cool Off',saved['note'])
        self.assertIn('14/20',saved['extra'])
        emergency = describe(Board((7,12),(15,72),(5,5,5),cards=((3,3),)))
        self.assertIn('0/9',emergency['note'])
        self.assertIn('100% to 0%',emergency['note'])

    def test_cooling_preview_distinguishes_recovery_and_limit(self):
        import runpy
        preview = runpy.run_path('coach.pyw')['cooling_preview']
        b = Board((14,16),(15,72),(1,1,5),cards=((1,4),(2,4),(3,4),(4,3),(5,1)))
        notice = preview(b)
        self.assertIn('30% extra reveal', notice)
        self.assertIn('back at 13', notice)
        self.assertIn('Lv. 2 unreachable at limit 14', notice)
        self.assertIn('×2 → locked', notice)
        self.assertIn('back at 10', notice)
        self.assertEqual(preview(replace(b,rules=(9,))), '')
        self.assertEqual(preview(replace(b,cards=((3,4),))), '')

    def test_discard_panel_guides_selection(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = DiscardChoice((10,20),(1,72),((1,2),(3,1),(201,1),(201,1)),2)
        self.assertEqual(describe(b)['move'], 'Discard Bad Buzz 1 ×2')
        self.assertEqual(describe(replace(b,selected=((201,1),)))['move'], 'Discard Bad Buzz 1')
        self.assertEqual(describe(replace(b,selected=((3,1),)))['move'], 'Unselect Cool Off')
        self.assertEqual(describe(replace(b,selected=((201,1),)*2))['move'], 'Confirm discard')
        self.assertNotIn('Confirm', describe(replace(b,selected_blocked=1,blocked=1))['move'])

    @patch('game_feed.win32gui.IsWindow', return_value=True)
    @patch('game_feed.process.GetWindowThreadProcessId', return_value=(1, 2))
    def test_rule_prompt_before_shelf_and_return_to_bottles(self, _pid, _window):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        m = object.__new__(Match)
        m.window, m.pid = 1, 2
        m.discard_choice = lambda turn: None
        m.capacity = lambda: 6
        m.draw_weights = lambda: DEFAULT_DRAWS
        m.main, m.progress = 10000, 20000
        m.main_type, m.progress_type, m.rule_type = 1, 2, 3
        m.choice_phase = None
        m.live = lambda *_: True
        m.objects = lambda: [(30000,4)]
        m.choice_widget_offset = lambda kind: 0x4d8
        m.ptr = {10000+0x1e8:40000, 30000+0x4d0:50000, 30000+0x4d8:60000,
                 30000+0x4e0:70000, 60000+16:80000, 10000+0x2b0:0}.__getitem__
        fields = {10000+0x37c:4, 40000+0x318:0, 10000+0xd0:5, 50000+0x34:9,
                  60000+0x784:200, 80000+0x58:0x7e9, 20000+0x238:514}
        m.integer = fields.__getitem__
        m.flag = {60000+0x780:1}.__getitem__
        m.hand = lambda: (((1,3),(2,3),(4,3),(5,1),(8,4)),0)
        m.meter = lambda offset: (10,12) if offset == 0xb0 else (14,72)
        m.array = {m.main+0x2b8: ()}.__getitem__
        m.shelf = lambda: self.fail('Rule prompt must not read bottle values')
        panel = describe(m.poll())
        self.assertIn('RULE CHOICE', panel['phase'])
        self.assertIn('Brain Fog', panel['glasses'])
        self.assertIn('200 coins', panel['price'])
        self.assertEqual(panel['move'], 'Change')
        fields[50000+0x34] = 3
        self.assertEqual(describe(m.poll())['move'], 'Accept')
        fields[10000+0xd0] = 3
        m.objects = lambda: []
        m.shelf = lambda: (1,1,5)
        m.array = lambda *_: ()
        m.patterns = lambda: ()
        board = m.poll()
        self.assertIsInstance(board, Board)
        self.assertEqual(board.pool, (1,1,5))
        self.assertIsNone(board.change_cost)

    def test_reset_public_pool(self):
        m = object.__new__(Match)
        m.main, m.progress = 10000, 20000
        m.card_type, m.drink_type = 1, 2
        m.live = lambda *_: True
        m.ranks = lambda: {1:2, 8:3}
        m.array = {20000+0x2f0:(30000,40000,50000), 20000+0x2e0:(60000,)}.get
        m.ptr = {60000+0xa0:70000}.__getitem__
        m.flag = {30000+0xa1:1,50000+0xa1:1,60000+0x48:1,60000+0x49:0,
                  70000+0xa1:1}.__getitem__
        m.read = lambda addr,n: b'\1\0' if addr == 40000+0x130 else b'\0\0'
        # No address exists for the blocked card's identity.
        m.integer = {10000+0xd8+8:0,10000+0xd8+0x34:0,30000+0x7c:70,
                     30000+0x34:1,50000+0x7c:0,70000+0x34:8}.__getitem__
        self.assertEqual(m.reset_candidates(), ((1,3),(8,4)))

    def test_trick_panel(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = Board((12,15),(14,18),(5,5,5),cards=((8,1),))
        self.assertIn('Prefer Water', describe(b)['note'])
        shelf = replace(b,placed=False,change_cost=100,coins=200)
        self.assertEqual(describe(shelf)['move'],'Change')
        self.assertIn('Heaven or Hell', describe(replace(shelf,coins=99))['extra'])
        self.assertIn('Original bottles',describe(replace_glass(b,0,-3))['pool'])
        self.assertIn('redraw pool unavailable',describe(replace(b,cards=((10,1),)))['extra'])

    def test_follow_flip_and_check_across_animation(self):
        m = object.__new__(Match)
        b = Board((9,22), (3,36), (1,1,5), cards=((8,2),(1,1)))
        m.follow_cards(b)
        m.follow_cards(replace(b, cards=((1,1),)))
        flipped = m.follow_cards(replace(b, cards=((1,1),),known=(9,None,None)))
        self.assertEqual(ranges(flipped), [[9],[1,5],[1,5]])
        checked = m.follow_cards(replace(b, cards=(),known=(9,1,None)))
        self.assertEqual(ranges(checked)[2], [1,5])
        self.assertFalse(m.follow_cards(replace(b,turn=2)).possible)

    def test_track_doping_until_next_turn(self):
        m = object.__new__(Match)
        b = Board((13,33), (3,36), (1,1,5), cards=((7,3),))
        m.follow_cards(b)
        self.assertEqual(m.follow_cards(replace(b,cards=())).doping, 2)
        self.assertEqual(m.follow_cards(replace(b,turn=2)).doping, 0)

    @patch('game_feed.win32gui.IsWindow', return_value=True)
    @patch('game_feed.process.GetWindowThreadProcessId', return_value=(1, 2))
    def test_opening_turn(self, _pid, _window):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        m = object.__new__(Match)
        m.window, m.pid = 1, 2
        m.discard_choice = lambda turn: None
        m.capacity = lambda: 6
        m.draw_weights = lambda: DEFAULT_DRAWS
        m.main, m.progress = 10000, 20000
        m.main_type, m.progress_type, m.drink_type = 1, 2, 3
        m.live = lambda *_: True
        fields = {m.main+0x37c:0, m.main+0xd0:3, m.progress+0x238:382,
                  30000+0x4c:1, 40000+0x4c:5, 50000+0x4c:1}
        m.integer = fields.__getitem__
        m.ptr = lambda _: 0
        m.array = lambda addr, *args: (30000,40000,50000) if addr == m.main+0xc8 else ()
        m.meter = lambda offset: (1,12) if offset == 0xb0 else (1,72)
        m.hand = lambda: (((2,3),), 0)
        m.price = lambda: 120
        m.patterns = lambda: ()

        opening = m.poll()
        self.assertEqual(opening.turn, 0)
        self.assertEqual(opening.pool, (1,1,5))
        self.assertEqual(describe(opening)['move'], 'Lock In')
        self.assertIn('OPENING', describe(opening)['phase'])
        m.glasses = lambda: (True, (None,)*3, (1,)*3)
        self.assertEqual(describe(m.poll())['move'], 'Drink any glass')
        fields[m.main+0xd0] = 1
        with self.assertRaisesRegex(Waiting, 'Waiting for three bottles'):
            m.poll()

    def test_price_tracks_button(self):
        m = object.__new__(Match)
        m.offer = (10000, 123)
        m.live = lambda *_: True
        m.ptr = {10000+0x4e0:20000, 20000+16:30000}.__getitem__
        fields = {30000+0x58:0x7e9, 20000+0x784:0, 10000+0x4e8:0}
        m.integer = fields.__getitem__
        self.assertEqual(m.price(), 0)
        fields[10000+0x4e8] = 20
        self.assertIsNone(m.price())
        fields[20000+0x784] = 20
        self.assertEqual(m.price(), 20)
        fields[30000+0x58] = 42
        self.assertIsNone(m.price())

    def test_panel_changes_phase(self):
        import runpy
        describe = runpy.run_path('coach.pyw')['describe']
        b = Board((12,15), (14,18), (5,5,5), placed=False, change_cost=20, coins=200)
        panel = describe(b)
        self.assertEqual(panel['move'], 'Change')
        self.assertIn('20 coins', panel['price'])
        self.assertIn('50%', panel['roll'])
        self.assertEqual(describe(replace(b, coins=10))['move'], 'Lock In')
        self.assertNotIn('roll', describe(replace(b, placed=True)))

    def test_closed_glass_is_never_followed(self):
        m=object.__new__(Match)
        m.main=0
        m.drink_type=1
        m.array=lambda addr:[20000,30000,10000]
        m.flag=lambda addr:int(addr==20000+0x2ed)
        m.live=lambda *_:True
        m.integer=lambda addr:5
        def ptr(addr):
            if addr in (10000+0x2e0,30000+0x2e0):
                self.fail('closed glass pointer accessed')
            return addr if addr%10000==0x1b8 else 0
        m.ptr=ptr
        m.read=lambda addr,n:struct.pack('<d',addr//10000*26) if n==8 else struct.pack('<f',1)
        self.assertEqual(m.glasses()[1],(None,5,None))
        m.flag=lambda addr:1
        with self.assertRaises(Waiting):
            m.glasses()

    def test_blocked_card(self):
        m=object.__new__(Match)
        m.progress=m.card_type=0
        m.ranks=lambda:{}
        m.array=lambda *_:(10000,20000)
        m.live=lambda *_:True
        m.read=lambda addr,n:b'\x00\x01' if addr<20000 else b'\x01\x00'
        m.integer=lambda addr:self.fail('hidden or sealed identity read')
        self.assertEqual(m.hand(),((),2))


if __name__ == '__main__':
    unittest.main()
