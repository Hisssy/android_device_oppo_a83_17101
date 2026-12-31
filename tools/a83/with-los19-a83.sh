#!/usr/bin/env bash
# Present the common checkout at its original path, with disposable A83 writes.
# Only the selected output directory is bound through to persistent storage.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")/../.." && pwd -P)
source "$root/tools/a83/los19-paths.sh"
a83_los19_paths "$root" "${1:?usage: with-los19-a83.sh LOS_SOURCE COMMAND ...}"
shift
[[ $# -gt 0 ]]
[[ $(git -C "$src/.repo/manifests" rev-parse HEAD) == cbe1696822ac0165e00c64b89af3dc3190204893 ]]
mkdir -p "$out" "$root/out/a83/runs"
exec 9>"$out/.a83-build.lock"
flock -n 9 || { echo "A83 OUT_DIR is busy" >&2; exit 1; }
scratch=$(mktemp -d "$root/out/a83/runs/los19-view.XXXXXXXX")
cleanup() {
    # OverlayFS creates this internal directory with mode 000.
    if [[ -d $scratch/work/work ]]; then chmod u+rwx "$scratch/work/work"; fi
    rm -r -- "$scratch"
}
trap cleanup EXIT
mkdir "$scratch"/{upper,work}
export A83_LOS_OUT="$out" OUT_DIR=out
unset OUT_DIR_COMMON_BASE
cd /
unshare --user --map-root-user --mount --propagation private bash -euc '
    src=$1 scratch=$2 uid=$3 gid=$4
    shift 4
    mount -t overlay overlay -o "lowerdir=$src,upperdir=$scratch/upper,workdir=$scratch/work,userxattr,xino=off,index=off" "$src"
    mkdir -p "$src/out"
    mount --bind "$A83_LOS_OUT" "$src/out"
    cd "$src"
    exec unshare --map-user="$uid" --map-group="$gid" -- "$@"
' a83-view "$src" "$scratch" "$(id -u)" "$(id -g)" "$@"
