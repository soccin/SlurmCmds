# ~/.slurm_utils.sh

#
# In the sbatch scripts add
# ```
# source ~/Code/SLURM/slurm_utils.sh
# ```
#

_slurm_finish() {
    local exit_code=$?
    echo ""
    echo "------------------------------------------------------------"
    if [ $exit_code -eq 0 ]; then
        echo "FinalStatus: Successfully completed."
    else
        echo "FinalStatus: FAILED with exit code: $exit_code"
    fi
    echo
    seff $SLURM_JOB_ID
    echo "------------------------------------------------------------"
    return $exit_code
}

trap _slurm_finish EXIT
