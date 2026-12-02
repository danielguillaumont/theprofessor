# Research credits

The Professor's core math is established research. It does not claim to have invented
shortest-path interdiction or edge blocking for Active Directory attack graphs.

## Foundations

- **Shortest-path network interdiction.** E. Israeli and R. K. Wood, "Shortest-path network
  interdiction", *Networks* 40(2), 97–111, 2002. The defender removes arcs within a budget to
  maximise the attacker's shortest path; the inner shortest path is dualized to get a single
  mixed-integer program. Our exact solver follows this construction (BUILD_PLAN §6.2).
- **k shortest loopless paths.** J. Y. Yen, "Finding the k shortest loopless paths in a
  network", *Management Science* 17(11), 712–716, 1971. Used by Moscow.
- **Maximum flow / minimum cut.** Moscow's min cut uses Dinic's blocking-flow algorithm
  (E. A. Dinic, 1970) on removal-cost capacities.

## Active Directory hardening (University of Adelaide and collaborators)

- M. Guo, J. Li, A. Neumann, F. Neumann, H. Nguyen. "Practical Fixed-Parameter Algorithms for
  Defending Active Directory Style Attack Graphs". AAAI 2022.
  <https://ojs.aaai.org/index.php/AAAI/article/view/21167>
- M. Guo, M. Ward, A. Neumann, F. Neumann, H. Nguyen. "Scalable Edge Blocking Algorithms for
  Defending Active Directory Style Attack Graphs". AAAI 2023.
  <https://ojs.aaai.org/index.php/AAAI/article/view/25701>
- Y. Zhang, M. Ward, M. Guo, H. Nguyen. "A Scalable Double Oracle Algorithm for Hardening Large
  Active Directory Systems". ACM AsiaCCS 2023. DOI 10.1145/3579856.3590343.
- Y. Zhang, M. Ward, H. Nguyen. "Practical Anytime Algorithms for Judicious Partitioning of
  Active Directory Attack Graphs". IJCAI 2024, pp. 7074–7081.
  <https://www.ijcai.org/proceedings/2024/782> (publishes source code and data).
- H. Q. Ngo, M. Guo, H. X. Nguyen. "Adaptive Wizard for Removing Cross-Tier Misconfigurations
  in Active Directory". IJCAI 2025, pp. 7661–7669. DOI 10.24963/ijcai.2025/852.
  <https://www.ijcai.org/proceedings/2025/852>

## How The Professor differs

The contribution is engineering and practice, not new math:

1. **Robust mode**: fixes that stay optimal across thousands of sampled cost tables, with a
   stability score per fix.
2. **Veto loop**: an administrator rejects a fix and the solver re-solves with that edge locked.
3. **Fix or detect in one model**: removal is full interdiction; a detection is partial
   interdiction that raises the attacker's noise cost.
4. **Hybrid identity**: AD and Entra ID through BloodHound CE exports and OpenGraph.
5. **A real tool**: install, UI, exports, and benchmarks against published research code.

## Comparison with the IJCAI 2024 code

`bench/ijcai24_compare.py` runs the IJCAI 2024 authors' published Spiral algorithm and The
Professor on the same graphs, and records the results in `bench/RESULTS.md`. The two tools solve
different problems:

- IJCAI 2024 maximizes the number of start nodes cut off from Domain Admins, using b unit-cost
  edge removals.
- The Professor maximizes the attacker's cheapest weighted route under an admin-hour budget.

Both run on the same reduced graph (Tier Zero merged into one target, unit removal costs), and
every plan is scored on both objectives. Their repository has no license, so their code is
fetched into the gitignored `private/` folder at run time and never committed.

Their code runs unmodified, with Gurobi as published, under the size-limited license that ships
with pip `gurobipy`. That limit means only graphs whose cut model fits within 2,000 constraints
are compared. DECISIONS.md entry 20 lists the runtime adjustments: seeding, and reaching Gurobi
through `gurobipy` instead of the `gurobi_cl` binary.

## Pathfinding semantics

Which edges an attacker can walk is taken from BloodHound CE v9.10.1's own schema
(`src/professor/kinds.py`), and Moscow's reachability is checked against a running BloodHound CE
(`bench/bhce_compare.py`, results in `bench/RESULTS.md`).
