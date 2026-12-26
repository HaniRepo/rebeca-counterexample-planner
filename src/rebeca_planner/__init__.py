"""Counterexample-guided bounded spatial and temporal planning over Timed Rebeca.

Only the verified finite, point-grid, single-delayed-command abstraction is
implemented. Hardware and case studies intentionally live elsewhere.
"""
from .model import (Hazard, Case, Candidate, Day10Error, DS, DA, time_at_step,
                    collision_witnesses, residence_witnesses, analytical_unsafe,
                    generate_model, parse_report, learned_cut, run_strategy,
                    oracle_verifier)
from .grid import k_shortest_prefix_paths, make_candidates
from .rmc import PROPERTY, verify_one

__all__ = ['Hazard','Case','Candidate','Day10Error','DS','DA','time_at_step',
           'collision_witnesses','residence_witnesses','analytical_unsafe',
           'generate_model','parse_report','learned_cut','run_strategy',
           'oracle_verifier','k_shortest_prefix_paths','make_candidates',
           'PROPERTY','verify_one']
