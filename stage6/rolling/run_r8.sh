#!/bin/bash
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd $ROOT/stage6/scripts
job() { tag=$1; y=$2; wd=$3; tv=$4; sf=$5; if [ "$tag" = p30_R1_b832 ]; then export BUY_MULT=0.991955; fi
  COSTSET=v2 NO_COLD=1 TV=$tv STOCK=$sf python3 rolling_horizon.py $tag $y $wd 2>/dev/null | tail -1; }
export -f job
{ for tag in p30_R0 p30_R1_b832; do for y in 2006 2009 2014 2022 2024; do echo "$tag $y 14 dual 0.95"; done; done
  for wd in 2 3; do for tag in p30_R0 p30_R1_b832; do for y in $(seq 2001 2025); do echo "$tag $y $wd dual 0.95"; done; done; done
  for sf in 0.8 1.0; do for tag in p30_R0 p30_R1_b832; do for y in $(seq 2001 2025); do echo "$tag $y 2 dual $sf"; done; done; done
  for tag in p30_R0 p30_R1_b832; do for y in $(seq 2001 2025); do echo "$tag $y 2 floor 0.95"; done; done; } \
 | xargs -P 4 -L 1 bash -c 'job $0 $1 $2 $3 $4'
echo ALLDONE
