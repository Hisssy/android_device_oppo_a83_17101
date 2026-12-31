# Sourced by A83 build and signing tools. Relative output paths use the
# device workspace, never the shared LineageOS checkout.
a83_los19_paths() {
    local project=$1 checkout=${2:-${A83_LOS_SOURCE:-$1/../../android-source/lineage-19.1}}
    src=$(realpath -e -- "$checkout")
    out=${OUT_DIR:-out/los19}
    [[ $out == /* ]] || out="$project/$out"
    out=$(realpath -m -- "$out")
    if [[ ! -d $src/.repo || -L $src/out ||
          $out/ == "$src/"* || $src/ == "$out/"* ||
          $project/out/a83/runs/ == "$out/"* || $out == "$project/los19" ||
          $out/ == "$project/los19/"* || -d $out/.repo ]]; then
        echo "Expected a LOS checkout and a separate A83 output directory: $src, $out" >&2
        return 1
    fi
}
