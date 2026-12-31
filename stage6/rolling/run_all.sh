#!/bin/bash
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd $ROOT/stage6/scripts
job() { tag=$1; y=$2; wd=$3; if [ "$tag" = p30_R1_b832 ]; then export BUY_MULT=0.991955; fi
  COSTSET=v2 NO_COLD=1 python3 rolling_horizon.py $tag $y $wd 2>/dev/null | tail -1; }
export -f job
{ for wd in 2 3; do for tag in p30_R0 p30_R1_b832; do for y in $(seq 2001 2025); do echo "$tag $y $wd"; done; done; done; echo "p30_R0 2014 14"; } \
 | xargs -P 4 -L 1 bash -c 'job $0 $1 $2'
echo ALLDONE
