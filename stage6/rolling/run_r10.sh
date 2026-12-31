#!/bin/bash
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd $ROOT/stage6/scripts
job() { tag=$1; y=$2; sc=$3; if [ "$tag" = p30_R1_b832 ]; then export BUY_MULT=0.991955; fi
  COSTSET=v2 NO_COLD=1 TV=dual TVSCALE=$sc STOCK=0.95 python3 rolling_horizon.py $tag $y 2 2>/dev/null | tail -1; }
export -f job
{ for sc in 0.8 1.2; do for tag in p30_R0 p30_R1_b832; do for y in $(seq 2001 2025); do echo "$tag $y $sc"; done; done; done; } | xargs -P 4 -L 1 bash -c 'job $0 $1 $2'
echo RHDONE
cd $ROOT/stage5/scripts
COSTSET=v2 NO_COLD=1 BAT_MULT=1.5 RATE=0.13 PUMP_ETA=0.45 python3 run5.py --tag R0_sens_adverse --regime R0 2>&1 | tail -1
COSTSET=v2 NO_COLD=1 BAT_MULT=1.5 RATE=0.13 PUMP_ETA=0.45 BUY_MULT=0.991955 CAP_MAX=100 python3 run5.py --tag R1_sens_adverse --regime R1 2>&1 | tail -1
echo ALLDONE
