#!/bin/sh
set -eu
base=/data/local/tmp/a83-battery

valid_run() {
    case "$1" in
        ''|[!a-zA-Z0-9]*|*[!a-zA-Z0-9._-]*) return 1 ;;
    esac
}

valid_interval() {
    case "$1" in ''|*[!0-9]*) return 1 ;; esac
    [ "$1" -ge 2 ] && [ "$1" -le 60 ]
}

record() {
    directory=$1
    interval=$2
    battery=/sys/class/power_supply/battery
    logcat_pid=
    sleep_pid=

    cleanup() {
        [ -z "$sleep_pid" ] || kill "$sleep_pid" 2>/dev/null || :
        [ -z "$logcat_pid" ] || kill "$logcat_pid" 2>/dev/null || :
        wait || :
        sync
    }
    trap cleanup EXIT
    trap 'exit 0' INT TERM

    {
        printf 'started_epoch=%s\n' "$(date +%s)"
        printf 'interval_seconds=%s\n' "$interval"
        printf 'boot_id=%s\n' "$(cat /proc/sys/kernel/random/boot_id)"
        uname -v
    } > "$directory/session.txt"

    logcat -b kernel -v epoch -e 'FG_DAEMON_CMD_SET_KERNEL_(UI)?SOC[[:space:]]*=|FGADC_intr_end.*read_fg_hw_info|CHR_BATFULL|FG_INTR_CHR_FULL|fg_chr_full_int_handler|battery full!' \
        > "$directory/gauge.log" &
    logcat_pid=$!

    printf '%s\n' 'epoch_s,uptime_s,usb_online,ac_online,status,voltage_uv,current_ua,current_avg_ua,temperature_deci_c,ui_soc,net_discharge_uah_since_segment_start' > "$directory/power.csv"
    last_sync=0
    previous_unplugged=0 previous_current=0 previous_ticks=0
    discharge_uacseconds=0
    discharge_uah=0
    while kill -0 "$logcat_pid" 2>/dev/null; do
        status= voltage= current= average= temperature= capacity=
        while IFS='=' read -r key value; do
            case "$key" in
                POWER_SUPPLY_STATUS) status=$value ;;
                POWER_SUPPLY_VOLTAGE_NOW) voltage=$value ;;
                POWER_SUPPLY_CURRENT_NOW) current=$value ;;
                POWER_SUPPLY_CURRENT_AVG) average=$value ;;
                POWER_SUPPLY_TEMP) temperature=$value ;;
                POWER_SUPPLY_CAPACITY) capacity=$value ;;
            esac
        done < "$battery/uevent"
        read -r uptime _ < /proc/uptime
        usb=$(cat /sys/class/power_supply/usb/online)
        ac=$(cat /sys/class/power_supply/ac/online)
        seconds=${uptime%.*}
        fraction=${uptime#*.}
        ticks=$((seconds * 100 + 1$fraction - 100))
        unplugged=0
        if [ "$usb" = 0 ] && [ "$ac" = 0 ] && [ -n "$current" ]; then
            unplugged=1
            elapsed=$((ticks - previous_ticks))
            if [ "$previous_unplugged" = 1 ] && [ "$elapsed" -le "$((interval * 300))" ]; then
                # Integrate signed current in microamp-centiseconds.
                discharge_uacseconds=$(awk -v total="$discharge_uacseconds" \
                    -v prev="$previous_current" -v next_current="$current" -v dt="$elapsed" \
                    'BEGIN { printf "%.0f", total - (prev + next_current) * dt / 2 }')
                discharge_uah=$(awk -v total="$discharge_uacseconds" 'BEGIN { printf "%d", total / 360000 }')
            fi
            previous_current=$current
        fi
        previous_ticks=$ticks
        previous_unplugged=$unplugged
        printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$(date +%s)" "$uptime" \
            "$usb" "$ac" "$status" "$voltage" "$current" "$average" "$temperature" "$capacity" \
            "$discharge_uah" >> "$directory/power.csv"

        now=${uptime%.*}
        if [ "$((now - last_sync))" -ge 60 ]; then
            sync
            last_sync=$now
        fi
        sleep "$interval" &
        sleep_pid=$!
        wait "$sleep_pid"
        sleep_pid=
    done
    echo 'Kernel log reader exited.' >&2
    return 1
}

resume() {
    [ -r "$base/resume" ] || return 0
    IFS= read -r run < "$base/resume"
    valid_run "$run" || return 1
    start_directory="$base/$run"
    interval=$(sed -n 's/^interval_seconds=//p' "$start_directory/session.txt")
    valid_interval "$interval" || return 1
    boot=$(cat /proc/sys/kernel/random/boot_id)
    [ "$boot" != "$(sed -n 's/^boot_id=//p' "$start_directory/session.txt")" ] || return 0

    umask 077
    segment="$start_directory/boots/$boot"
    mkdir -p "$start_directory/boots"
    [ ! -e "$segment" ] || return 0
    mkdir "$segment"
    printf '%s\n' "$$" > "$segment/pid"
    record "$segment" "$interval" </dev/null > "$segment/error.log" 2>&1
}

case "${1:-}" in
    __record) record "$2" "$3"; exit ;;
    __resume) resume; exit ;;
esac

usage() {
    echo 'Usage: battery-log.sh {start RUN [SECONDS]|persist RUN|status RUN|stop RUN|pull RUN DESTINATION}' >&2
    exit 2
}

[ "$#" -ge 2 ] || usage
action=$1
run=$2
shift 2
valid_run "$run" || usage
case "$action:$#" in
    start:0|start:1)
        interval=${1:-10}
        valid_interval "$interval" || usage ;;
    persist:0|status:0|stop:0|pull:1) ;;
    *) usage ;;
esac

serial=${A83_SERIAL:?Set A83_SERIAL to the target device serial}
target=${A83_ADB_TARGET:-$serial}
device() { adb -s "$target" "$@"; }
[ "$(device shell -T getprop ro.serialno)" = "$serial" ] || exit 1
[ "$(device shell -T getprop ro.product.board)" = full_oppo6763_17101 ] || exit 1
[ "$(device shell -T getprop sys.boot_completed)" = 1 ] || exit 1
directory="$base/$run"

case "$action" in
    start)
        device shell -T "umask 077; mkdir -p '$base' && mkdir '$directory'"
        device push "$0" "$directory/logger.sh" >/dev/null
        device shell -T "umask 077; nohup sh '$directory/logger.sh' __record '$directory' '$interval' </dev/null >'$directory/error.log' 2>&1 &
            pid=\$!
            echo \"\$pid\" >'$directory/pid'
            sleep 1
            if kill -0 \"\$pid\" && [ -s '$directory/power.csv' ]; then
                printf '%s\\n' '$directory'
            else
                cat '$directory/error.log'
                exit 1
            fi" ;;
    persist)
        device shell -T "set -e; umask 077
            test -s '$directory/session.txt'
            if [ -f '$base/resume' ] && [ \"\$(cat '$base/resume')\" != '$run' ]; then
                echo 'Another session is armed for boot resume.' >&2
                exit 1
            fi
            printf '%s\\n' '$run' > '$base/resume.tmp'
            mv '$base/resume.tmp' '$base/resume'
            sync" ;;
    status|stop)
        device shell -T "
            segment='$directory/boots/'\$(cat /proc/sys/kernel/random/boot_id)
            matcher='/system/etc/a83-battery-log.sh __resume'
            if [ ! -d \"\$segment\" ]; then
                segment='$directory'
                matcher='$directory/logger.sh __record '
            fi
            if [ '$action' = stop ] && [ -f '$base/resume' ] && [ \"\$(cat '$base/resume')\" = '$run' ]; then
                rm '$base/resume' && sync || exit 1
            fi
            pid=\$(cat \"\$segment/pid\") || exit 1
            if [ -r /proc/\$pid/cmdline ] &&
                tr '\\000' ' ' </proc/\$pid/cmdline | grep -Fq \"\$matcher\"; then
                if [ '$action' = stop ]; then kill -TERM \"\$pid\"; else echo \"running pid=\$pid\"; fi
            else
                echo 'stopped'
            fi
            tail -n 2 \"\$segment/power.csv\" | tr -d '\\000' | tail -n 1" ;;
    pull)
        mkdir -p "$1"
        device pull "$directory/session.txt" "$directory/power.csv" "$directory/gauge.log" "$directory/error.log" "$1/"
        if device shell -T test -d "$directory/boots"; then
            device pull "$directory/boots" "$1/"
        fi ;;
esac
