# Teacher shard lifecycle recovery

The first teacher shard1 attempt completed96 native games but its wrapper failed
with ProcessLookupError/ESRCH at the shared base worker's os.getpgid check as the
native process exited. Its folder, request, failure and source remain preserved.

Before any retry, archive the original stable R2 wrappers. Apply a new R2-only
lifecycle guard which suppresses ESRCH only when poll/wait observes native exit0.
Nonzero exits and children still alive/unobserved remain failures. Do not alter
the shared supervisor, any R1 file, model or native runtime.

Retry only failed shard1, with identical tasks, seeds, controls and settings,
into outputs/teacher-01-retry. Pin inputs/teacher-shards.json before that retry:
shards0/2/3 use their original complete folders; shard1 uses the retry folder.
Choose this mapping solely because of wrapper failure, never its game outcomes.
The failed attempt is not in the scored union and its outputs are not deleted.

Score exactly384 unique design cells through that mapping. Keep the original
teacher threshold and all runtime/task/hash/replay checks unchanged. No teacher
result qualifies a trained bot, starts fitting, or permits a long run.
