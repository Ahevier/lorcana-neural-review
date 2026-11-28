# Bounded fit approval — November 28, 2026

Root reviewed the complete validated 768-game /96,500-record corpus, passed
native/build/control checks, all69 Python interface checks, the full actual
runtime binding and all three concrete fit/outer-request/resource packets.
The three fixed small fits are approved sequentially, with no automatic
gameplay, promotion, deck change or long run.

- Runtime binding SHA256:
  `df90dfe575a167355eb31959cf66a6fd07d963dfb5eec2313de5984d36a869bb`.
- Corpus run/summary:
  `e4a44269097ff2dd75971ac1c3865c97acdcef102cbc654561165c575171f7d6`.
- Pass1 command:
  `3b1c8cbd5b0ff8807eaeb6a3c1632be60e318997f9947c59ca8be9edb912aec0`.
- Pass4 command:
  `7222766888655d6e5057118aa34b84d4628494360c9671555ad86c6c5c49317f`.
- Pass12 command:
  `6cb91af8928e7ff15b0417c26cdaafec5f8a62cabf4b49a902468f0b6aa46803`.

Each starts independently from original migrated V6 and uses the unchanged
generic trainer: full policy CE plus actual-outcome value MSE, q_weight0,
batch512, LR/WD1e-4, residual decay1/drop.25, practice share0, threads2,
seed98330000000 and fixed deal-grouped holdout rule. Expected optimizer steps
are177,710,2130. Usable corpus counts are90,861 train /5,639 held out.

Each600-second supervised fit pins360 training-safe artifacts and1,683
separate hash-only provenance artifacts. Both maps are protected by the actual
outer supervisor. Evaluation-only files retain their markers and are never
passed as training examples. The actual completed outer execution must pass
before an inner result is admitted.

Preserve every finite result and any failure. Do not change recipes, sample
weights, data, pass counts, source, models or budgets based on outcomes/losses.
Stop on incomplete output, a failed job or exhausted allowance. G8 remains
accepted; deck mutations/search and long training remain off. Gameplay
selection and independent qualification follow their fixed separate protocol.
