# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Personal SLURM wrappers that keep LSF/OpenLava habits (`bsub`, `bjobs`)
working on a Slurm 25.11 cluster, plus a few job helpers. There is no
build, no test suite, and no linter installed. Check Python syntax with
`python3 -c "import ast; ast.parse(open('bjobs.py').read())"`.

The repo is also reachable as `~/Code/SLURM`. The live commands are
symlinks in `~/bin`, so editing a file here changes the command at once:

| Command  | Target       | Language |
|----------|--------------|----------|
| `bjobs`  | `bjobs.py`   | Python   |
| `bsub`   | `bsub`       | Perl     |
| `sbatch` | `sbatch`     | bash     |
| `bSync`  | `bSync`      | bash     |

`/usr/bin/bjobs` and `/usr/bin/bsub` are the system copies from
`slurm-openlava`. `attic/` holds old versions (including the bash
`bjobs` and the unmodified `bsub.orig`) for reference only.

## Scripts

- **`sbatch`**: wraps `/usr/bin/sbatch`. Finds the script argument,
  writes a temporary copy next to it with `export SBATCH_SCRIPT_DIR=...`
  and `IRIS_VAR1` inserted after the leading comment block (so `#SBATCH`
  directives still parse), and submits that. It avoids
  `--export=...,VAR=val` because a non-ALL `--export` breaks on
  isca001/bic_devs. With no script argument it execs sbatch unchanged.
- **`bsub`**: SchedMD's openlava `bsub` with local changes. It builds
  an `/usr/bin/sbatch` command line (the absolute path, so it bypasses
  the `sbatch` wrapper). Local additions:
  - a `.bsub` key=value defaults file in the current directory
  - time-based partition choice: under 120 min goes to
    `cmobic_short,cpushort`, otherwise `cmobic_cpu`; default time
    `1:59:00`
  - `-w` LSF dependency expressions translated to `--dependency`
  - mail options `-B`, `-N`, `-u`, `--mail-type`

  `-W` takes sbatch time format, not LSF format. Documentation is POD
  at the end of the file (`--man`).
- **`bjobs.py`**: two output modes.
  - Default: reproduces the old bash `bjobs` (now in `attic/bjobs`).
    squeue does all column formatting (its truncation rules differ by
    field), with columns joined by `\x1f` so Python can split, rewrite
    pending reasons (DEPEND/PRIOR/RESRC), sort numerically by job ID,
    and select columns. Unknown arguments pass through to squeue.
  - `-s/--short`: Python port of the system Perl `bjobs`, reading
    `squeue --all --json`; accepts job IDs only.
  - `-f/--fields` and `-H/--no-header` work in both modes. `-n` is not
    used because squeue's `-n` is `--name`.

  The docstring is the `--man` text; keep it in sync with the options.
- **`bSync`**: waits for jobs by ID or by name regex, polling squeue,
  then checks final states in sacct. Job IDs are reused, so the sacct
  query is limited to the user's jobs since one day before start. Exit
  codes: 0 all COMPLETED, 1 failure or missing record, 2 usage, 3 query
  failed three times.
- **`slurm_utils.sh`**: sourced from job scripts; an EXIT trap that
  prints the final status and `seff` for the job.

## Testing bjobs.py

The queue changes between runs, so compare against captured squeue
output instead of live runs: put a stub `squeue` that `cat`s
`$FAKE_SQUEUE_FILE` first on `PATH`, capture real output once (both the
`\x1f`-joined format and `--json`), and diff the old and new versions on
the same capture. With all columns, default mode matched `attic/bjobs`
byte for byte on a real capture. Expected differences: sort order when
job IDs cross a digit boundary (bash `sort -V` gets it wrong), and the
width with no terminal (138 here, 80 from `tput`).

## Other files

`bjobs_bsub_vs_system.md` (2026-11-11) compares the local `bsub` and the
old bash `bjobs` with the system copies and lists suspected bugs. Parts
of it predate `bjobs.py` and the `~/bin` links.
