#!/bin/sh
# One-shot installation on a marked build copy with a reviewed, read-only staging disk.
set -eu
umask 077
test "$#" -eq 3
test "$(id -u)" = 0
test "$(/usr/bin/systemd-detect-virt --vm)" = kvm
test "$(ls /sys/class/net)" = lo
test "$(cat /sys/class/block/vdb/ro)" = 1
stage=/run/dincharya-uat-stage
mkdir -m 0700 "$stage"
mount -t ext4 -o ro,noload,nodev,nosuid,noexec /dev/vdb "$stage"
trap 'umount "$stage"' EXIT
installer="$stage/source/tools/uat/isolated/vm_bootstrap_install/install.py"
# The installer creates the 0755 state/input directories and the bootstrap tree the unprivileged postgres child
# reads; under the private umask above its own mode checks would refuse them.
umask 022
env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C /usr/bin/python3 -I -S -B "$installer" provision \
    --copy-id "$1" --source "$stage/source" \
    --source-manifest "$stage/source.json" --source-manifest-sha256 "$2" \
    --input-manifest "$stage/input.json" --input-manifest-sha256 "$3" \
    --runtime-inventory /run/dincharya-uat-build-inventory.json \
    --python /opt/dincharya-timeshift-venv/bin/python
umount "$stage"
trap - EXIT
sync
systemctl poweroff
