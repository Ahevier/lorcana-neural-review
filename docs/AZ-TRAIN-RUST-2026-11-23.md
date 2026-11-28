# The AlphaZero trainer in Rust (branch planner-train, Nov 22-23, 2026)

Branch `planner-train`, cut from main b3a7638 (move features v1-v4, board evidence block, speed work). Lab branch
`py-train-rs` (from py-next 61f2cc0) adds the loop option and the Python-side checks. Nothing was merged, and no
experiment's binaries were touched.

## Why

Every change to the network's move features had to be written twice, in Rust (az.rs, for play) and in Python
(planner/az_net.py, for training), then proven equal by an az_probe parity check. `bin az_train` trains with az.rs's
own `move_features`, so the features now exist in one language. Training is about 1% of a loop generation; the
goal is one implementation, not speed.

## What it is

- `crates/planner/src/az_train.rs`: the records (`Data`), the validation split, the standardisation, the network's
  loss and gradients, Adam, evaluation, training, and the `lorcana-az-net/1` file. Feature vectors come from
  az.rs `move_features` of the recorded `MoveCode`; records are read by az.rs `read_move_record`, the new inverse
  of `move_record` (so the record layout is defined once as well).
- `crates/planner/src/pycompat.rs`: numpy's `default_rng` stream (SeedSequence -> PCG64 -> `Generator.integers`),
  float16 decoding, Python's `json.dumps(indent=1)` text.
- `crates/planner/src/bin/az_train.rs`: the command line.

```
az_train init --encoder ENC.json --out NET.json [--h1 256 --h2 128 --p 64] [--seed S] [--moves 1|2|3|4]
az_train train --data DIR [DIR ...] --init NET.json --encoder ENC.json --out NET.json [--steps N | --passes P]
         [--batch 512] [--lr 1e-3] [--wd 1e-4] [--value-weight 1] [--q-weight 0] [--standardize] [--seed S]
         [--generation G] [--made-by TEXT] [--allow-v1-records] [--clip-positions] [--threads T]
az_train parity --probe PROBE.jsonl --encoder ENC.json [--net NET.json]
az_train split --data DIR ... --encoder ENC.json [--clip-positions]          (checks against Python)
az_train grads --data DIR ... --init NET.json --encoder ENC.json --out G.json [--batch B] [--seed S] ...
az_train --identity
```

`init` and `train` take Python's options and write Python's files: the same header keys in the same order, the same
`training` record (steps, batch, lr, wd, value_weight, q_weight, seed, moves, records, train_decisions,
validation_start, validation_end, running, seconds), plus one new entry, `training.trainer` (this program, its
build, its thread count).

Differences from Python, all deliberate:
- `init`'s random weights are not numpy's (numpy draws normals with a ziggurat whose tables are not reproduced): a
  fresh network differs from Python's of the same seed. He scaling and zero output layers are the same.
- `init --moves` takes 1-4 (Python's takes 1 or 2).
- `--threads T` splits each batch into T parts. Results depend on T only through the order of the gradient sums,
  and a run is reproducible for a given T.
- `parity` checks az_probe's feature hashes against az.rs `move_features`, and with `--net` the probe's values and
  logits against the trainer's own forward pass: the trainer's network against the search's (AzNet).
- It refuses some malformed input Python would accept or meet later: position indices not strictly increasing
  within a decision, and kinds or card rows out of range (checked before training starts, not at the first bad
  batch).

## How it computes

Same mathematics as az_net.py, computed sparsely. Positions have about 180 nonzero values out of 1000; move
features about 35 out of 750. The standardised input z = (x - mean) / std is dense, so layer 1 starts every
position from b1 + W1 z0 (z0 = the standardised value of a zero input) and adds each nonzero input's column scaled
by x / std, as AzNet folds it. Layer 1's weight gradient is computed as G_i + z0_i (sum_b da1 - S_i), with G and S
summed over the positions where input i is nonzero. An input that never varies (z = 0 everywhere) then gets a
gradient of exactly 0, as in Python, rather than the rounding left over from two large sums.

What Rust reproduces exactly:
- the records, `--clip-positions`, the unusable decisions;
- the validation split;
- the standardisation (float64, Python's summation order);
- the batches: the same seed draws the same decisions, step for step;
- Adam with weight decay (float32 with numpy's casts of the Python constants, Python's order of operations);
- the header text and the `.bin`.

What it does not reproduce exactly: the sums in the forward and backward passes. They run over sparse rows in
Rust and through blocked dense BLAS products in numpy, so each gradient differs from Python's by float32 rounding.

## Correctness

`cargo test --profile planner -p lorcana-planner --lib az_train pycompat` and `--test az_train`:

- **Finite differences** (f64, a small random network, every weight of every array): the backward pass matches
  central differences to 1e-5 relative. Also: f32 against f64; the forward pass against a dense hand computation.
- **numpy's stream**: SeedSequence states, raw PCG64 draws, and `integers` for ranges of 1, 3, 517, 1000, 2^32 - 1,
  2^32 (including the 32-bit draw buffer carried between calls), all equal to numpy 2.3.5's.
- **The fixture** (`tests/data/az_train`, written by the lab's `planner/az_train_rs_fixture.py`): 56 synthetic
  decisions over record versions 1-4, every code field random, two networks (move features 4 and 2).
  - The split is identical; the standardisation is identical bit for bit; `--clip-positions` counts are identical.
  - Loss statistics are within 1e-5 of Python's, and every gradient array within 1e-4 of the array's scale: both
    networks, 1 and 3 threads, f32 and f64.
  - The constant input's gradient is exactly 0 in both.
  - Two Adam steps on fixed gradients equal Python's bit for bit.
  - Three training steps: validation and running statistics within 1e-4 relative; every weight but b2p within
    7e-6 (see "What differs").
  - The saved header and `.bin` equal Python's byte for byte.
  - The trainer's forward pass equals AzNet::eval within 1e-5 (values) and 1e-4 relative (logits).
  - The command line trains exactly as the library does and refuses older records without `--allow-v1-records`.
- **Real data** (T7-same, T4-lr gen-001..003: 493,031 decisions):
  - `split`: 468,698 training and 24,333 validation decisions, the same lists as Python's (sha256 of the ids).
  - `grads` on the first batch `--seed 0` draws (512 decisions, 3,153 moves, q-weight 0.5): the same ids. Loss
    statistics within 1e-7. Every gradient array within 2.6e-5 of its scale; b2p is noise in both (below).
    The exact-zero pattern of w1's gradient is identical.
  - `parity` on 179 az_probe decisions (1,926 feature vectors): all feature hashes equal. Value within 4.6e-7 and
    logits within 2.3e-5 of AzNet::eval (Python's: 1.4e-6, 1.5e-5).

## Equivalence in practice

**Setup.**
- From T7-same, on T4-lr gen-001..003: 468,698 training and 24,333 validation decisions.
- 2,000 steps of 512 (about 2.2 passes, like a loop generation), seed 0, q-weight 0.5, wd 1e-4.
- Two learning rates: lr 1e-4 (T7's) and lr 1e-3 (the loop's default).
- Python with Accelerate limited to 2 threads; Rust with 1 and 2 threads.
- One run at a time, niced, on a machine at load ~70 (experiments running).

Validation at the end of each run (24,333 decisions; all runs started from the same 0.508361 value loss and
1.394982 policy loss):

| run | value loss | policy loss | top-1 |
|---|---|---|---|
| Python, lr 1e-4 | 0.516370 | 1.395046 | 0.63136 |
| Rust, 2 threads, lr 1e-4 | 0.516260 | 1.395047 | 0.63042 |
| Rust, 1 thread, lr 1e-4 | 0.516383 | 1.395050 | 0.63063 |
| Python seed 1, lr 1e-4 | 0.517277 | 1.395050 | 0.62849 |
| Python, lr 1e-3 | 0.534478 | 1.401558 | 0.62130 |
| Rust, 2 threads, lr 1e-3 | 0.536275 | 1.401748 | 0.62047 |
| Rust, 1 thread, lr 1e-3 | 0.542904 | 1.401728 | 0.61875 |
| Python seed 1, lr 1e-3 | 0.540247 | 1.401490 | 0.61846 |
| Python seed 2, lr 1e-3 | 0.534923 | 1.402390 | 0.61443 |

How far apart pairs of runs end. The last column is the RMS weight difference divided by the first run's RMS change
from T7-same, for the trunk (w1, w2) and the policy (ua, uh):

| pair | Δ value | Δ policy | Δ top-1 | weights apart |
|---|---|---|---|---|
| Python vs Rust 2 threads, lr 1e-4 | -0.000110 | +0.000002 | -0.00095 | 8% ; 8% |
| Python vs Rust 1 thread, lr 1e-4 | +0.000013 | +0.000005 | -0.00074 | 8% ; 7% |
| Rust 1 vs 2 threads, lr 1e-4 | -0.000123 | -0.000003 | -0.00021 | 8% ; 7% |
| Python seed 0 vs seed 1, lr 1e-4 | +0.000907 | +0.000004 | -0.00288 | 69% ; 77% |
| Python vs Rust 2 threads, lr 1e-3 | +0.001797 | +0.000191 | -0.00082 | 75% ; 53% |
| Python vs Rust 1 thread, lr 1e-3 | +0.008426 | +0.000170 | -0.00255 | 74% ; 52% |
| Rust 1 vs 2 threads, lr 1e-3 | -0.006630 | +0.000020 | +0.00173 | 74% ; 52% |
| Python seed 0 vs seed 1, lr 1e-3 | +0.005769 | -0.000067 | -0.00284 | 106% ; 102% |
| Python seed 0 vs seed 2, lr 1e-3 | +0.000445 | +0.000832 | -0.00686 | 105% ; 104% |

Python with 1 BLAS thread instead of 2 gives bit-identical weights at both learning rates: Accelerate's sums do
not depend on its thread count. So Python cannot show how much rounding alone moves a run. Rust 1 vs 2 threads can:
same arithmetic, only the order of the gradient sums differs.

**Reading.**
- At lr 1e-4 Rust follows Python's trajectory closely: validation within 1.2e-4 (value), 5e-6 (policy) and 1e-3
  (top-1), weights 8% of their movement apart. That is the same distance as Rust from itself with another thread
  count, and about 8 times smaller than a change of seed.
- At lr 1e-3 any rounding difference grows until the runs are about as far apart in weights as different seeds
  (75% vs 105%). Their validation numbers land in the same range as Python's own seeds: value 0.5345-0.5402 for
  Python, 0.5363 and 0.5429 for Rust. That includes Rust against itself: two thread counts end 0.0066 apart.
- The runs agree as well as two runs of one program with different rounding can.

## What differs, and why

- **Summation order.** Every forward and backward sum runs over sparse rows here and through blocked dense products
  in numpy. Each gradient element differs by float32 rounding: measured at most 2.6e-5 of the array's scale on a
  real batch. Nothing else in a step differs. The batches are the same; the standardisation, the targets and the
  Adam arithmetic are identical.
- **Layer 1's arithmetic** is AzNet's fold (b1 + W1 z0 plus x / std columns), not Python's dense
  (x - mean) / std. Values agree within rounding; this is also the arithmetic the search uses.
- **Gradients that are 0 but for rounding.**
  - b2p's gradient is sum(p - pi) / B, exactly 0 in exact arithmetic, in Python as in Rust. It is rounding noise
    (2e-8 on the real batch), and Adam turns any nonzero gradient into a step of about lr, so b2p wanders by
    noise in both programs. It changes no output: a softmax ignores a shift.
  - The same happens on small batches to bp, uh and the columns of ua that a decision's moves share (its bucket,
    its about card) when a policy unit is active for every move of each decision. Each such decision contributes
    w2p * sum(p - pi) = 0.
  - These weights differ by steps of lr between the two programs, from the first step on. The tests allow for it:
    all weights within 6 lr, 99% within 1e-5.
- **Divergence.** Over thousands of steps, rounding differences grow (see above): at lr 1e-3 the runs end as
  different as two seeds. Bit-identical runs would need numpy's exact BLAS summation order, which is not
  reproducible outside Accelerate.
- **init** draws its normals with Box-Muller from numpy's PCG64 stream, not with numpy's ziggurat.

## Speed

The same 2,000-step runs (training seconds include both 24,333-decision evaluations; the machine was under load, so
wall clock is noisy):

| trainer | training seconds | wall | CPU seconds | decisions/s | peak memory |
|---|---|---|---|---|---|
| Python, Accelerate 2 threads | 23.1-27.9 | 24.2-29.4 | 16.4-17.2 | 37,000-45,000 | 1.6 GB |
| Rust, 1 thread | 45.6-48.3 | 46.3-49.0 | 29.0-29.6 | 21,000-23,000 | 0.96 GB |
| Rust, 2 threads | 21.2-21.9 | 21.8-22.4 | 38.4-39.4 | 47,000-49,000 | 0.97 GB |

- Rust needs about 1.8x Python's CPU time. Python's large products run on Accelerate's matrix unit; Rust adds sparse
  rows on the CPU.
- With 2 threads, Rust is slightly faster than Python in wall-clock time.
- Rust's peak memory is about 40% lower (0.96 vs 1.6 GB for these 493,031 decisions).
- For a loop generation (about 640 steps on a 4-generation window) that is seconds either way.
- Profile, one thread (macOS `sample`):
  - layer 1's backward sums, about 30%;
  - layer 1's forward, about 20%;
  - Adam, about 6%;
  - everything else (layer 2, the policy, building the feature vectors), the rest.

## The loop

Lab branch `py-train-rs`: `planner/az_loop.py --trainer rust [--train-threads T]` runs `BIN/az_train` (from `--bin`)
for net 0 and every training step, with the same arguments; the default `--trainer python` is unchanged. A run keeps
its trainer (az_loop refuses to resume a run with changed settings). `planner/test_az_loop_trainer.py` checks that
both trainers get the same arguments and, where the binary is built, that both train alike through the loop's own
command. `planner/az_train_rs_check.py` repeats the split and gradient checks on any data:
`python3 -B -m planner.az_train_rs_check grads --bin BIN --data ... --init NET --encoder ENC`.

## Follow-ups (not done here)

- **AzNet::eval's shortcuts assume code invariants that move_features does not.** `move_logits` skips version 3's
  numbers when `fight` is 0, and version 4's when neither the actor nor the target is present. `move_features`
  (and Python's `features`) always reads `to_def`, `to_atk`, `exposed` and `exposed_free`. az.rs `move_codes`
  sets those only together (a challenge preview always sets `fight`; exposure only comes with a quester or singer),
  so real codes agree. A code that broke the pairing would be trained on numbers the search ignores. The fixture's
  random codes do break it: `tests/az_train.rs` compares the trainer with AzNet on codes that keep the invariants.
  Making the skips test the fields themselves would close the gap.
- **Noise-driven steps.** b2p (always), and on small batches bp, uh and ua's shared columns, take Adam steps of
  about lr driven by rounding noise, in Python as in Rust. b2p could be frozen or dropped, since it never changes a
  probability; whether the others matter for real batch sizes is untested.
- **Speed**, if it ever matters: fused multiply-adds (`mul_add`) in the sparse rows, or summing layer 1's
  gradient by input over the batch instead of by position.
- The Python trainer (planner/az_train.py, az_net.py's training half) stays as it is. Retire it once the loop has
  switched.
