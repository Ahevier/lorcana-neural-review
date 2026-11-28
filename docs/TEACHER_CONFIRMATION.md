# Independent teacher confirmation

The original384-game diagnostic scored54.1667%, with an ordinary paired-deal95% interval49.7728–58.5606%. It did NOT satisfy the lower-bound requirement in ONPOLICY_REPAIR.md. Keep that result and its protocol unchanged; it is not reclassified as a pass and no training data has been collected.

Resolve the teacher uncertainty with ONE new, independent1,152-game/288-deal block. Freeze the same G8 checkpoint, encoder, native executable and settings: teacher1,024 versus student64 simulations, cpuct.75, fpu.2, one knowledge-safe world, no noise, frozen G8 value/opening models and winning-turn guard1,024 nodes/depth32. Preserve unchanged provided source decks, both pilot roles and starting players, and the equal floor for all twelve training pairs. Use seed96,631,000,000–96,631,000,287 and sample key `air-chain:teacher-depth-confirmation-001`.

This new block independently requires at least52% and an ordinary paired-deal95% lower bound above50%, all1,152 games and four cells per deal complete, with zero engine/replay errors. Report it separately from the original384; never pool them to rescue a failure. The bigger fixed sample is chosen before these new deals are played. It changes neither model nor search parameters.

Only a pass of this independent confirmation may enable the already bounded288-game on-policy collection. If it fails or is inconclusive, do not collect from this teacher under this repair. Retain the build tooling and reconsider the teacher hypothesis. This teacher result cannot promote a trained student, authorize a long run or change published G8. A student still needs both fresh, separate gameplay gates in ONPOLICY_REPAIR.md.
