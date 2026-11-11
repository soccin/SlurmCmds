# Bug report: bSync ID mode reports a reused job ID's old state

Script: `~/bin/bSync`, ID mode (`bSync [-i SECONDS] ID...`)
Date: 2026-11-11
Severity: high. It fails a pipeline at once while the real job is
still queued.

## Symptom

`processBatch.sh` (Map/H) submitted the Sarek driver and called
`bSync -i 300 $SMAP_JOB` straight away. bSync exited 1 in the same
second:

```
[2026-11-11 11:14:58] bSync: waiting for 1 job(s): 9140139
9140139|c7721eab-9e4f-4b20-8fbd-4fa4289e6bca|CANCELLED by 0
[2026-11-11 11:14:58] bSync: ERROR: not all job(s) ended COMPLETED
```

Job 9140139 (`SMAP_H`, user soccin) was not cancelled. It was PENDING
(reason Priority) in `cmobic_cpu`, both then and afterward.

## Cause

ID mode uses `sacct` to decide whether a job is still active:

```
STATES=$(query sacct -X -n -P -j $IDS -o JobID,JobName,State)
```

`sacct` reads the accounting database (slurmdbd), not the controller.

1. The database is updated after the controller, so a job that was
   just submitted may not be in it yet.
2. The database keeps every past job. Job IDs on this cluster have
   been reused, and 9140139 already belonged to another user's job:

   ```
   $ sacct -X -n -P -D -j 9140139 -S 2020-01-01 -o JobID,JobName,State,Submit,End,User
   9140139|c7721eab-...|CANCELLED by 0|2026-08-20T04:28:13|2026-08-20T14:11:59|myersm2
   9140139|SMAP_H|PENDING|2026-11-11T11:14:58|Unknown|soccin
   ```

   (`MaxJobId` is 20000000, so this is not wraparound at the maximum.
   It is not known why the ID was reused.)
3. Without `-D`, `sacct -j` shows only the newest record for each ID,
   whichever user owns it. Before the new job reached the database, the
   newest record was the August job.
4. bSync counted that row: one row, state not in `$ACTIVE`, so
   `TOTAL >= $#` and `RUNNING == 0`. It left the loop, found the state
   was not `COMPLETED`, and exited 1.

Adding `-u $USER` would not fix this. One of your own old jobs can
have the same ID, and the lag in step 1 would still be there.

## Fix

Wait on `squeue` and use `sacct` only for the final state, the same
way pattern mode already works.

- `squeue` asks slurmctld. A job is listed there as soon as `sbatch`
  returns, and only live jobs are listed, so an old job with the same
  ID cannot appear.
- Poll `squeue -h -j $IDS -o '%i'` until none of the IDs are listed.
- After that, run the existing `sacct` final-state check. By then the
  new job's record is in the database and is the newest one for that
  ID.

Detail to handle: slurmctld drops a finished job after `MinJobAge`
(300 s on this cluster). Then `squeue -j` prints
`slurm_load_jobs error: Invalid job id specified` and exits 1:

```
$ squeue -h -j 1
slurm_load_jobs error: Invalid job id specified
```

With `-i 300`, a short job can end and be dropped between polls. If
every requested ID has been dropped, squeue errors as above. Count
that as "all ended", not as a query failure, so `query()` does not
retry it three times and exit 3. When only some IDs have been dropped,
squeue lists the live ones and returns 0. Check this on the cluster
with one live ID and one dropped ID before relying on it.

Optional hardening for the final `sacct` call: add `-S` with the time
bSync started, minus a margin, so records from before the wait are
left out.

## Reproduce

Submit any job and call bSync on it in the same second, choosing a job
whose ID already has an older accounting record. Or, without
submitting, run bSync's `sacct` line on an ID that only exists in
history (e.g. one from `sacct -D` above): ID mode takes that record's
old state as the job's current state.
