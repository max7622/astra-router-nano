#!/bin/sh
# Read-only; run ONLY on a booted lab candidate with local console access.
set -eu
printf '\n== Platform ==\n'
uname -a
cat /proc/meminfo
cat /proc/mtd
printf '\n== Selected settings (no credentials) ==\n'
for k in hw_nat_mode sw_nat_mode sfe_enable fw_enable_x misc_http_x https_wopen sshd_wopen upnp_enable_x; do
  printf '%s=' "$k"; nvram get "$k"
done
printf '\n== Interfaces and routes ==\n'
ip link show
ip route show
ip -6 route show || true
printf '\n== Queue support and statistics ==\n'
tc -V
tc -s qdisc show
printf '\n== Loaded modules ==\n'
cat /proc/modules
printf '\n== Recent system log ==\n'
logread | tail -n 100
