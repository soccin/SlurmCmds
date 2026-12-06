# SlurmCmds

Scripts that sit in front of the standard Slurm commands. They keep
LSF habits (`bsub`, `bjobs`) working on Slurm and fix a few problems
with the stock commands.

| Command          | What it does                                               |
|------------------|------------------------------------------------------------|
| `bjobs`          | List your jobs in a compact squeue view (`-s` for LSF format) |
| `bsub`           | Submit a job with LSF-style options                        |
| `sbatch`         | Real `sbatch`, plus `$SBATCH_SCRIPT_DIR` in the job        |
| `bSync`          | Wait for jobs; exit 0 only if all ended `COMPLETED`        |
| `slurm_utils.sh` | Source in a job script to log its final status and `seff`  |

## Install

Link the commands into a directory ahead of `/usr/bin` on your `PATH`:

```bash
git clone git@github.com:soccin/SlurmCmds.git ~/Code/SLURM
ln -s ~/Code/SLURM/bjobs.py ~/bin/bjobs
ln -s ~/Code/SLURM/bsub ~/bin/bsub
ln -s ~/Code/SLURM/sbatch ~/bin/sbatch
ln -s ~/Code/SLURM/bSync ~/bin/bSync
```

## Notes

- `bsub -W` takes sbatch time format: `-W 5:00` is five minutes, not
  five hours. Without `-q`, jobs under two hours go to the short
  partitions; the default time is `1:59:00`. A `.bsub` file in the
  current directory can set `partition`, `job_name`, `mail_user` and
  `mail_type`.
- `bSync` takes job IDs or a regex on job names:
  `bSync '^align_' && echo done`.
- `bjobs --man` and `bsub --man` print full help.
- Partition names in `bsub` are specific to our cluster; edit them near
  the top of the file for yours.
