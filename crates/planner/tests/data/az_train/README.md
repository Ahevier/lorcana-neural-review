# az_train fixture

Python's answers that `tests/az_train.rs` checks the Rust trainer (`src/az_train.rs`, `bin az_train`) against:
small synthetic az_selfplay records of every move-record version, two small networks, and what
planner/az_train.py and planner/az_net.py make of them (the split, the standardisation, `--clip-positions`, one
batch's loss and gradients, two Adam steps on fixed gradients, three training steps, a saved header).

Written on Nov 22, 2026 by the lab's `planner/az_train_rs_fixture.py` (branch py-train-rs; numpy 2.3.5, Accelerate)
with the card table `data/encoder-v4.json`:

```
python3 -B -m planner.az_train_rs_fixture <engine-rs>/crates/planner/tests/data/az_train
```

`planner/az_train_rs_fixture.py`'s docstring lists every file. The records and networks are fixed by their seeds;
the gradient files depend on numpy's BLAS only in their last bits (the tests compare them with tolerances, except
`adam.json` and `format.json`, which must match bit for bit and do not depend on BLAS).
