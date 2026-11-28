# Current-runtime teacher check

Freeze this protocol and PLAN.md before games. This is an evaluation-only check
of the original G8 network at two search budgets, not a learned candidate gate.

- Exact first-repair eval_games SHA256:
  b1523f093479911282fd75e4adc851432ea893518875b84bc4bd179b75f074af.
- Both actors, critics and mulligan models use original G8 weights:
  c5060c17b119a93167977e9c6c4c9cea28d08bc6ee50e32756d730926f7bdcab.
- Side A explicitly uses 1,024 simulations; side B explicitly uses64. Both use
  known-information redeal with one world, cpuct.75, native-f32(.2) FPU, no noise,
  value:4,4,32 mulligans and the same1024-node/depth32 certified-win guard.
- Generate96 deals from the unchanged supplied twelve-pair bank using seeds
  98,150,000,000 through98,150,000,095 and sample argon-full-policy:teacher-001.
  Preserve both starting players and both physical pilot seats:384 games.
- Four disjoint shards of24 complete deals/96 games. At most four native workers
  and one supervised heavy job at a time, each under1,800 seconds.
- Validate explicit side budgets and all model/delegate identities. The native
  legacy identical_search_settings flag is not treated as proof of equal budgets.
  Validate exact tasks, setup, source decks, seeds, runtime, full cell union,
  successful replay and zero errors/unfinished/missing games.
- Score mean of the96 four-cell deal means. Use sample standard deviation of
  those means divided by sqrt(96) for the cluster standard error. Pass only if
  score>=.52 and score-1.6448536269514722*SE>.50, with complete valid evidence.
- A pass permits root review for full-policy collection only. No fitting,
  confirmation, mutation, deployment, paid compute or long run follows here.

Unfinished second-repair Rust sources are not teacher executable inputs. Pin only
the frozen first-repair runtime/source manifest and the stable task/validator,
control models, this protocol and PLAN.md. Preserve all failures and outputs.
