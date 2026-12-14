import runpy
import unittest
from dataclasses import replace

from forecast import DiscardChoice
from strategy import Board, RuleChoice

describe = runpy.run_path('coach.pyw')['describe']


class TestPanel(unittest.TestCase):
    def test_last_call_unknown_end_reduces_confidence_even_with_no_bust(self):
        b = Board((1,80), (17,20), (1,1,1), rules=(14,), patterns=((0,1),))
        data = describe(b)
        self.assertIn('Last Call stays', data['outlook'])
        self.assertIn('Low', data['confidence'])
        self.assertIn('Unresolved 100%', data['outlook'])

    def test_triple_proposal_with_sudden_death_makes_every_drink_lethal(self):
        b = RuleChoice(2, 20, 50, (10,20), (2,30), (), 4, rules=(8,))
        data = describe(b)
        self.assertEqual(data['move'], 'Change')
        self.assertIn('Sudden Death', data['phase'])
        self.assertIn('15', data['note'])

    def test_unknown_liver_cannot_establish_safe_survival(self):
        b = Board((18,20), (17,20), (5,5,5), cards=((104,1),(6,1)), turn=6)
        data = describe(b)
        self.assertIn('Smash', data['move'])
        self.assertIn('Liver', data['confidence'])

    def test_older_liver_expires_before_newer_copy(self):
        from evidence import Effect, Evidence
        b = Board((15,20), (10,20), (5,5,5), cards=((103,1),)*2, turn=5,
                  patterns=((3,1),), draws=((1,1,1),),
                  evidence=Evidence(5, effects=(Effect(103,4,6), Effect(103,5,7))))
        self.assertIn('Win 100%', describe(b)['outlook'])
        later = replace(b, femme=(5,20))
        self.assertIn('Bust 100%', describe(later)['outlook'])

    def test_win_on_sixth_drink_and_open_match_at_limit(self):
        b = Board((0,50),(0,6),(1,1,1),patterns=((0,1),),draws=((1,1,1),))
        self.assertIn('Win 100%', describe(b)['outlook'])
        self.assertIn('Unresolved 100%', describe(replace(b, femme=(0,70)))['outlook'])

    def test_two_cool_offs_are_needed_to_force_a_win(self):
        b = Board((20,22), (8,20), (12,12,12), cards=((3,2),)*2)
        data = describe(b)
        self.assertEqual(data['move'].count('Cool Off'), 2)
        self.assertIn('Forced win', data['odds'])

    def test_spend_last_reroll_to_win(self):
        b = Board((18,20), (19,20), (5,5,5), placed=False,
                  change_cost=20, coins=20, patterns=((0,1),))
        data = describe(b)
        self.assertEqual('Change', data['move'])
        self.assertIn('reserve', data['note'])
        self.assertEqual('Lock In', describe(replace(b, coins=None))['move'])

    def test_observed_substitutions_in_reroll_and_following_deal(self):
        from evidence import Evidence
        # Same pattern, observed with a Water substitution under Triple.
        b = Board((17,20), (14,20), (3,3,3), rules=(2,3), patterns=((0,1),),
                  evidence=Evidence(shelves=(((2,3),0,(-9,-9,-9),24),)), placed=False)
        data = describe(b)
        self.assertIn('Bust 0%', data['roll'])
        self.assertIn('observed', data['confidence'])
        b = replace(b, placed=True, pool=(-9,-9,-9), you=(0,20), femme=(19,20))
        self.assertIn('Unresolved 100%', describe(b)['outlook'])

    def test_observed_end_of_last_call_changes_next_deal(self):
        from evidence import Evidence
        b = Board((0,40), (18,20), (1,1,1), turn=3, rules=(14,), patterns=((0,1),),
                  evidence=Evidence(3, transitions=((4,(14,),(),24),)))
        data = describe(b)
        self.assertIn('Win 100%', data['outlook'])
        self.assertNotIn('if Last Call stays', data['outlook'])
        self.assertIn('observed', data['confidence'])


class TestReplay(unittest.TestCase):
    def test_old_result_rejected_even_if_same_board_returns(self):
        from session import Session
        b = Board((12,15), (14,18), (5,5,5), cards=((8,1),))
        with Session() as s:
            first = s.observe(1, b)
            self.assertTrue(s.publish(first, describe(first.board)))
            s.observe(2, replace(b, cards=()))
            s.observe(3, b)
            self.assertFalse(s.publish(first, describe(first.board)))
            self.assertIsNone(s.panel)

    def test_delayed_flip_correction_restart_disconnect_and_reset(self):
        from session import Session
        from tempfile import TemporaryDirectory
        from pathlib import Path
        b = Board((12,15), (14,18), (5,5,5), cards=((8,1),))
        result = replace(b, cards=(), known=(9,None,None))
        with TemporaryDirectory() as d:
            file = Path(d)/'history.json'
            with Session(file) as s:
                job = s.observe(1, b)
                s.publish(job, describe(job.board))
                s.observe(2, replace(b, cards=()))
                s.observe(3, result)
                s.observe(4, result)
                s.disconnect()
                self.assertEqual(s.estimate(100,-3), (1,.5))
                self.assertEqual(s.stats()['losses'], 0)
                s.correct(0, 9)
                self.assertEqual(s.estimate(100,-3), (0,.5))
                self.assertEqual(s.flips[0]['inferred'], -3)
                self.assertEqual(s.flips[0]['drink'], 9)
            with Session(file) as s:
                self.assertEqual(s.estimate(100,9), (1,.5))
                s.reset()
            with Session(file) as s:
                self.assertEqual(s.flips, [])

    def test_personalize_only_after_twenty_matching_attempts(self):
        from session import Session
        b = Board((12,15), (14,18), (5,5,5), cards=((8,1),))
        with Session() as s:
            for i in range(21):
                play = replace(b, turn=i)
                if i == 19:
                    play = replace(play, you=(14,17), cards=((8,2),))
                decision = s.observe(i*2, play)
                s.publish(decision, describe(decision.board))
                s.observe(i*2+1, replace(play, cards=(), known=(-3,None,None)))
                if i == 19:
                    self.assertEqual((19,.5), s.estimate(100,-3))
                    self.assertEqual((1,.5), s.estimate(50,-3))
            self.assertTrue(.5 < s.estimate(100,-3)[1] < .55)
            panel = describe(s.observe(50, replace(b, turn=21)).board)
            self.assertIn('personal', panel['note'])
            self.assertNotIn('Win 50%', panel['odds'])
            self.assertNotIn('Forced', panel['odds'])

    def test_verified_results_adherence_and_horizon(self):
        from session import Session
        b = Board((12,15),(14,18),(5,5,5), cards=((8,1),))
        with Session() as s:
            for turn, end, you, femme in ((1,1,13,28),(2,2,15,28),(3,19,12,19)):
                job = s.observe(turn*10, replace(b,turn=turn))
                s.publish(job, describe(job.board))
                s.observe(turn*10+1, replace(b,turn=turn,cards=(),known=(-3,None,None)))
                s.resolved(turn*10+2,end,(you,15),(femme,18))
                s.resolved(turn*10+3,end,(you,15),(femme,18))
            stats = s.stats()
            self.assertEqual((stats['wins'], stats['overkills'], stats['losses']), (2,1,1))
            self.assertEqual(stats['matched'], 3)
            self.assertEqual(stats['followed'], 3)
            self.assertEqual(stats['within_span'], 1)
            self.assertEqual(stats['forecast_wins'], 1.5)

    def test_refinement_keeps_near_tie_but_accepts_proof(self):
        from session import Session
        with Session() as s:
            job = s.observe(1, Board((1,20),(15,20),(1,1,5)))
            def advice(move, win, forced=False):
                return dict(move=move, _forecast=dict(action=move, win=win, overkill=0,
                            forced=forced, now=0, bust=0, turn=1, span=7))
            s.publish(job, advice('Drink Left', .99))
            self.assertFalse(s.publish(job, advice('Drink Right', 1.0)))
            self.assertTrue(s.publish(job, advice('Drink Right', 1.0, True)))
            self.assertEqual(s.panel['move'], 'Drink Right')

    def test_interrupted_search_reports_only_completed_lines(self):
        from session import Session
        from planning import analyze
        with Session() as s:
            job = s.observe(1, Board((10,20),(0,50),(1,5,9),cards=((8,1),)*6))
            data = analyze(job, describe, seconds=0)
            self.assertIn('incomplete', data['confidence'])
            self.assertNotIn('Forced', data['odds'])

    def test_public_turn_changes_teach_rule_timing_and_reset_clears_it(self):
        from session import Session
        b = Board((0,40), (18,20), (1,1,1), turn=3, rules=(14,), patterns=((0,1),))
        with Session() as s:
            for i in range(20):
                s.observe(2*i, b)
                s.observe(2*i+1, replace(b,turn=4,rules=()))
                s.disconnect()
            self.assertIn('Win 100%', describe(s.observe(40,b).board)['outlook'])
            s.reset()
            self.assertIn('Win 0%', describe(s.observe(41,b).board)['outlook'])

    def test_three_distinct_special_values_do_not_collapse_to_two(self):
        from evidence import Evidence
        b = Board((0,50), (0,50), (1,1,1), rules=(3,), patterns=((1,1),),
                  evidence=Evidence(depth=1, shelves=(((3,),1,(-3,1,5),30),)))
        self.assertIn('Unresolved 100%', describe(b)['outlook'])

    def test_early_analysis_finds_check_bless_double_despite_large_redraw(self):
        from session import Session
        from planning import analyze
        # A reveal identifies a 5, then Blessing and Double leave a 10.
        b = Board((12,20),(10,20),(1,5,5),cards=((1,1),(4,1),(2,1),(10,1),(8,1),(8,1)),
                  reset_pool=tuple((k,1) for k in range(1,11)))
        with Session() as s:
            data = analyze(s.observe(1,b), describe, .30, True)
            self.assertIn('Forced win',data['odds'])

    def test_meter_animations_and_disconnection_are_not_results(self):
        from session import Session
        b = Board((12,15),(14,18),(5,5,5))
        with Session() as s:
            s.observe(1,b)
            s.meters(2,1,(12,15),(19,18))
            s.meters(3,1,(12,15),(19,18))
            s.disconnect()
            self.assertEqual(s.stats()['wins'],0)
            s.observe(4,b)
            s.meters(5,1,(17,15),(19,18))
            s.meters(6,1,(17,15),(19,18))
            self.assertEqual(s.stats()['losses'],1)

    def test_unconfirmed_trick_tax_and_card_limit_cannot_prove_a_combo(self):
        b = Board((12,20), (10,20), (1,1,5), known=(1,1,5), cards=((2,1),(4,1)))
        self.assertIn('Forced win', describe(b)['odds'])
        for rules in ((19,), (12,)):
            panel = describe(replace(b,rules=rules))
            self.assertNotIn('Forced win', panel['odds'])
            self.assertIn('unconfirmed', panel['confidence'])

    def test_a_liver_of_unknown_age_can_reduce_kiss_transfer(self):
        b = Board((18,20), (11,20), (5,5,5), cards=((104,1),(9,1)))
        panel = describe(b)
        self.assertNotIn('Forced win', panel['odds'])

    def test_mismatched_flip_slot_is_not_following_a_recommendation(self):
        from session import Session
        b = Board((12,15), (14,18), (5,5,5), cards=((8,1),))
        with Session() as s:
            job = s.observe(1,b)
            s.publish(job,describe(job.board))
            s.observe(2,replace(b,cards=(),known=(None,None,-3)))
            self.assertEqual(s.stats()['followed'],0)

    def test_unseen_hellspirytus_cannot_prove_a_winning_reroll(self):
        b = Board((14,20),(19,20),(1,1,9),rules=(4,),placed=False,coins=20,change_cost=20)
        data = describe(b)
        self.assertEqual(data['move'],'Lock In')
        self.assertNotIn('secure the win',data['note'])

    def test_rule_change_without_danger_preserves_reserve(self):
        b = RuleChoice(14,20,20,(0,100),(29,30),(),2)
        self.assertEqual(describe(b)['move'],'Accept')

    def test_unverified_stack_is_conditional(self):
        b = Board((12,20),(0,20),(1,1,5),(1,1,5),((4,1),(4,1),(2,1)))
        panel = describe(b)
        self.assertNotIn('Forced win',panel['odds'])
        self.assertIn('Blessing',panel['confidence'])

    def test_discard_keeps_observed_duration(self):
        from session import Session
        b = Board((16,20), (15,20), (5,5,5), turn=1, patterns=((3,1),))
        with Session() as s:
            s.observe(1,b)
            s.observe(2,replace(b,turn=2,cards=((103,1),)))
            discard = DiscardChoice(b.you,b.femme,((103,1),(1,1)),1,turn=2,patterns=b.patterns)
            panel = describe(s.observe(3, discard).board)
            self.assertIn('Win 100%',panel['odds'])

    def test_other_rules_do_not_hide_last_call_assumption(self):
        from evidence import Evidence
        b = Board((0,30),(10,20),(1,1,1),rules=(14,),
                  evidence=Evidence(1,transitions=((2,(2,),(),30),)))
        self.assertIn('if Last Call stays',describe(b)['outlook'])

    def test_equal_win_paid_reroll_threshold(self):
        b = Board((1,50),(19,20),(3,3,3),placed=False,change_cost=10,coins=20,
                  rules=(2,),patterns=((0,7),(3,1)))
        self.assertEqual('Change',describe(b)['move'])
        self.assertEqual('Lock In',describe(replace(b,patterns=((0,8),(3,1))))['move'])

    def test_history_keeps_unknown_aim_out_of_timing_estimates(self):
        from session import Session
        b = Board((12,15),(14,18),(5,5,5),cards=((8,1),))
        with Session() as s:
            s.observe(1,b)
            s.observe(2,replace(b,cards=(),known=(9,None,None)))
            self.assertEqual(len(s.flips),1)
            self.assertEqual(s.estimate(100,9),(0,.5))

    def test_repeated_proposal_polls_do_not_inflate_observed_change_odds(self):
        from session import Session
        b = RuleChoice(9,20,100,(10,12),(15,30),((1,1),(2,1)),4)
        with Session() as s:
            for i in range(20):
                s.observe(i*3,b)
                s.observe(i*3+1,b)
                s.observe(i*3+2,replace(b,rule=2,coins=80))
                s.disconnect()
            data = describe(s.observe(60,b).board)
            self.assertIn('20 observed',data['confidence'])
            self.assertIn('Triple',data['confidence'])
