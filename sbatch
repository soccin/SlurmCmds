#!/bin/bash

SBATCH=/usr/bin/sbatch

# Common sbatch options that take arguments (not exhaustive but covers most cases)
# For short options, we only check the first two characters (e.g., -J)
OPTIONS_WITH_ARGS=(
    -a -A -b -c -C -d -D -e -G -i -J -L -M -N -n -o -p -q -Q -t -w -x
    --account --acctg-freq --array --batch --bb --bbf --begin --chdir
    --cluster-constraint --clusters --comment --constraint --container
    --core-spec --cores-per-socket --cpu-freq --cpus-per-gpu --cpus-per-task
    --deadline --delay-boot --dependency --distribution --error --exclude
    --export --export-file --gid --gpu-bind --gpu-freq --gpus --gpus-per-node
    --gpus-per-socket --gpus-per-task --gres --gres-flags --hint
    --input --job-name --licenses --mail-type --mail-user --mcs-label
    --mem --mem-bind --mem-per-cpu --mem-per-gpu --mincpus --network --nice
    --nodefile --nodelist --nodes --ntasks --ntasks-per-core --ntasks-per-gpu
    --ntasks-per-node --ntasks-per-socket --output --partition --power
    --priority --profile --qos --reservation --signal --sockets-per-node
    --switches --thread-spec --threads-per-core --time --time-min --tmp
    --uid --wckey --workdir --wrap
)

# Parse arguments to find script file
script_file=""
skip_next=false

for arg in "$@"; do
    if [ "$skip_next" = true ]; then
        skip_next=false
        continue
    fi

    # Check if it's a long option with value (--option=value)
    if [[ "$arg" == --*=* ]]; then
        continue
    fi

    # Check if it's an option (starts with -)
    if [[ "$arg" == -* ]]; then
        if [[ "$arg" == --* ]]; then
            option_name="$arg"
        else
            option_name="${arg:0:2}"
        fi

        for opt in "${OPTIONS_WITH_ARGS[@]}"; do
            if [ "$option_name" = "$opt" ]; then
                skip_next=true
                break
            fi
        done
        continue
    fi

    script_file="$arg"
    break
done

if [ -z "$script_file" ]; then
    exec "$SBATCH" "$@"
fi

# Get script directory
SCRIPT_PATH="$(readlink -f "$script_file")"
SCRIPT_DIR="$(dirname "$SCRIPT_PATH")"

# Build a temp copy of the script with our variables baked in. The exports must
# go AFTER all leading comment/blank lines (which is where the #SBATCH directives
# live), because SLURM stops parsing #SBATCH directives at the first executable
# line. Putting the exports up top would hide every #SBATCH directive from SLURM.
#
# We do this dance instead of passing --export=...,VAR=val because as of late
# Apr 2026, any non-ALL entry in --export triggers a user-env-retrieval probe
# that is broken on isca001 / bic_devs.
TMP_SCRIPT="$(mktemp --tmpdir="$SCRIPT_DIR" ".$(basename "$SCRIPT_PATH").XXXXXX")"
trap 'rm -f "$TMP_SCRIPT"' EXIT

awk \
    -v sd="$(printf '%q' "$SCRIPT_DIR")" \
    -v iv="$(printf '%q' "${IRIS_VAR1-}")" \
'
    BEGIN { inserted = 0 }
    !inserted && $0 !~ /^[[:space:]]*$/ && $0 !~ /^[[:space:]]*#/ {
        print "export SBATCH_SCRIPT_DIR=" sd
        print "export IRIS_VAR1=" iv
        inserted = 1
    }
    { print }
    END {
        if (!inserted) {
            print "export SBATCH_SCRIPT_DIR=" sd
            print "export IRIS_VAR1=" iv
        }
    }
' "$SCRIPT_PATH" > "$TMP_SCRIPT"

chmod --reference="$SCRIPT_PATH" "$TMP_SCRIPT"

# Replace the script file argument with the temp version
args=()
for arg in "$@"; do
    if [ "$arg" = "$script_file" ]; then
        args+=("$TMP_SCRIPT")
    else
        args+=("$arg")
    fi
done

"$SBATCH" "${args[@]}"
